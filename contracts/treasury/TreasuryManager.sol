// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {IYieldAdapter} from "../adapters/IYieldAdapter.sol";

/// @notice Experimental fixed-weight treasury controller. Local mocks only.
/// @dev Bound to one controller, including the experimental managed vault. All arithmetic uses raw
///      underlying units. Rebalancing requires exact NAV conservation; future
///      real adapters need explicit bounded slippage and liquidity policies.
contract TreasuryManager is ReentrancyGuard {
    using SafeERC20 for IERC20;

    uint256 public constant BPS = 10_000;
    uint256 public constant MAX_ADAPTERS = 8;
    uint256 public constant MAX_ROUNDING_DRIFT = 2; // raw asset units, per explicit adjustment
    IERC20 public immutable asset;
    address public immutable vault;
    uint16 public idleWeightBps = uint16(BPS);
    uint256 public configurationNonce;

    struct Allocation {
        IYieldAdapter adapter;
        uint16 weightBps;
        uint256 cap;
    }

    struct Snapshot {
        uint256 total;
        uint256 idle;
        uint256 idleTarget;
        uint256[] positions;
        uint256[] targets;
    }

    struct PositionFlows {
        uint256 supplied;
        uint256 recalled;
    }
    // Lifetime measured cash flows, including both exact and bounded actions.
    // Never reset on retirement/re-registration; no inferred principal or APR.
    mapping(address => PositionFlows) public positionFlows;
    Allocation[] private allocations;
    error InvalidAsset();
    error InvalidVault();
    error Unauthorized();
    error Busy();
    error InvalidWeights();
    error TooManyAdapters();
    error InvalidAdapter(address adapter);
    error InvalidLiquidityGroup(address adapter);
    error DuplicateAdapter(address adapter);
    error NonEmptyAdapter(address adapter);
    error ZeroAmount();
    error InsufficientIdle();
    error InsufficientLiquidity(uint256 requested, uint256 available);
    error UnexpectedAssetDelta();
    error UnexpectedPositionDelta(address adapter);
    error UnexpectedNAV();
    error InvalidAdjustment();
    error RoundingDriftExceeded();

    event AllocationConfigured(address indexed adapter, uint16 weightBps, uint256 cap);
    event ConfigurationUpdated(uint256 indexed nonce, uint16 idleWeightBps, uint256 count);
    event Funded(uint256 assets);
    event IdleReturned(uint256 assets);
    event LiquidityReturned(uint256 assets, uint256 liquidated);
    event PositionAdjusted(address indexed adapter, bool invest, uint256 assets, uint256 navBefore, uint256 navAfter);
    event Rebalanced(uint256 totalAssets, uint256 idleAssets, uint256 withdrawn, uint256 deposited, bool effectiveTargetsMet);

    constructor(IERC20 asset_, address vault_) {
        if (address(asset_).code.length == 0) revert InvalidAsset();
        if (vault_.code.length == 0 || vault_ == address(asset_)) revert InvalidVault();
        asset = asset_;
        vault = vault_;
    }

    modifier onlyVault() {
        if (msg.sender != vault) revert Unauthorized();
        _;
    }

    // Do not expose transient accounting during external protocol interactions.
    modifier notBusy() {
        if (_reentrancyGuardEntered()) revert Busy();
        _;
    }

    function accountingInProgress() external view returns (bool) { return _reentrancyGuardEntered(); }

    function allocationCount() external view returns (uint256) { return allocations.length; }
    function allocation(uint256 index) external view returns (Allocation memory) { return allocations[index]; }

    /// @notice Explicit allowlist and fixed weights; include an idle target.
    /// @dev Removing a funded adapter or adding a pre-funded unknown adapter
    ///      is forbidden. Keep a funded exit position with zero weight until empty.
    function configure(Allocation[] calldata next, uint16 idleBps) external onlyVault nonReentrant {
        if (next.length > MAX_ADAPTERS) revert TooManyAdapters();
        uint256 weights = idleBps;
        for (uint256 i; i < next.length; ++i) {
            IYieldAdapter adapter = next[i].adapter;
            _validateAdapter(adapter);
            _group(adapter);
            for (uint256 j; j < i; ++j) {
                if (address(next[j].adapter) == address(adapter)) revert DuplicateAdapter(address(adapter));
            }
            weights += next[i].weightBps;
            uint256 value = adapter.totalAssets(); // Unavailable NAV fails closed.
            if (!_registered(adapter) && (value != 0 || adapter.hasPosition())) revert NonEmptyAdapter(address(adapter));
        }
        if (weights != BPS) revert InvalidWeights();
        for (uint256 i; i < allocations.length; ++i) {
            IYieldAdapter previous = allocations[i].adapter;
            bool retained;
            for (uint256 j; j < next.length; ++j) {
                if (address(previous) == address(next[j].adapter)) { retained = true; break; }
            }
            if (!retained) {
                _validateAdapter(previous);
                if (previous.totalAssets() != 0 || previous.hasPosition()) revert NonEmptyAdapter(address(previous));
            }
        }
        delete allocations;
        idleWeightBps = idleBps;
        for (uint256 i; i < next.length; ++i) {
            allocations.push(next[i]);
            emit AllocationConfigured(address(next[i].adapter), next[i].weightBps, next[i].cap);
        }
        ++configurationNonce;
        emit ConfigurationUpdated(configurationNonce, idleBps, next.length);
    }

    /// @notice NAV is idle USDC plus each distinct position's reported NAV once.
    function totalAssets() external view notBusy returns (uint256) { return _snapshot().total; }
    function snapshot() external view notBusy returns (Snapshot memory) { return _snapshot(); }

    /// @notice Consistent NAV and conservative liquid backing in one view.
    /// @dev Any unavailable adapter quote reverts; never replace it with zero NAV.
    function liquiditySnapshot() external view notBusy returns (uint256 nav, uint256 liquid) {
        Snapshot memory s = _snapshot();
        (, liquid) = _liquidity(s);
        nav = s.total;
    }

    /// @notice Pull exactly assets from the bound vault into idle treasury cash.
    /// @dev Does not allocate or mint shares; requires an underlying allowance.
    function fund(uint256 assets) external onlyVault nonReentrant {
        if (assets == 0) revert ZeroAmount();
        uint256 beforeVault = asset.balanceOf(vault);
        uint256 beforeIdle = asset.balanceOf(address(this));
        asset.safeTransferFrom(vault, address(this), assets);
        _checkMovement(beforeVault, asset.balanceOf(vault), beforeIdle, asset.balanceOf(address(this)), assets);
        emit Funded(assets);
    }

    /// @notice Return idle cash only to the bound vault; no protocol liquidations.
    /// @dev Independent of quotes for known idle cash recovery. The future vault
    ///      must enforce share redemption and liquidity policies itself.
    function returnIdle(uint256 assets) external onlyVault nonReentrant {
        if (assets == 0) revert ZeroAmount();
        uint256 beforeIdle = asset.balanceOf(address(this));
        if (assets > beforeIdle) revert InsufficientIdle();
        uint256 beforeVault = asset.balanceOf(vault);
        asset.safeTransfer(vault, assets);
        _checkMovement(beforeIdle, asset.balanceOf(address(this)), beforeVault, asset.balanceOf(vault), assets);
        emit IdleReturned(assets);
    }

    /// @notice Return exactly assets to the bound vault, liquidating only the
    ///         shortfall after idle cash. Select the largest quote in each
    ///         potentially shared liquidity group, then use registry order.
    /// @dev Any unexpected failure reverts every earlier liquidation and transfer.
    ///      The configured idle target is a rebalancing target, not a withdrawal lock.
    function returnLiquidity(uint256 assets) external onlyVault nonReentrant {
        if (assets == 0) revert ZeroAmount();
        Snapshot memory s = _snapshot();
        (uint256[] memory quotes, uint256 available) = _liquidity(s);
        if (assets > available) revert InsufficientLiquidity(assets, available);
        uint256 remaining = assets > s.idle ? assets - s.idle : 0;
        uint256 liquidated = remaining;
        for (uint256 i; i < allocations.length && remaining != 0; ++i) {
            uint256 amount = Math.min(remaining, quotes[i]);
            if (amount == 0) continue;
            _withdrawExact(allocations[i].adapter, amount, s.positions[i]);
            s.positions[i] -= amount;
            remaining -= amount;
        }
        if (remaining != 0) revert InsufficientLiquidity(assets, assets - remaining);
        uint256 beforeIdle = asset.balanceOf(address(this));
        if (beforeIdle < assets) revert InsufficientIdle();
        uint256 beforeVault = asset.balanceOf(vault);
        asset.safeTransfer(vault, assets);
        _checkMovement(beforeIdle, asset.balanceOf(address(this)), beforeVault, asset.balanceOf(vault), assets);
        Snapshot memory finish = _snapshot();
        if (finish.total != s.total - assets) revert UnexpectedNAV();
        for (uint256 i; i < allocations.length; ++i) {
            if (finish.positions[i] != s.positions[i]) revert UnexpectedPositionDelta(address(allocations[i].adapter));
        }
        emit LiquidityReturned(assets, liquidated);
    }

    function _group(IYieldAdapter adapter) private view returns (bytes32 g) {
        g = adapter.liquidityGroup();
        if (g == bytes32(0)) revert InvalidLiquidityGroup(address(adapter));
    }

    function _liquidity(Snapshot memory s) private view returns (uint256[] memory quotes, uint256 available) {
        uint256 n = allocations.length;
        quotes = new uint256[](n);
        bytes32[] memory groups = new bytes32[](n);
        available = s.idle;
        // Never sum potentially overlapping quotes from the same pool.
        // Ties select the first registered position. Only the representative
        // is used by automatic holder recalls, keeping quote and action aligned.
        for (uint256 i; i < n; ++i) {
            IYieldAdapter adapter = allocations[i].adapter;
            groups[i] = _group(adapter);
            uint256 q = Math.min(s.positions[i], adapter.maxWithdraw());
            for (uint256 j; j < i; ++j) {
                if (groups[j] != groups[i] || quotes[j] == 0) continue;
                if (quotes[j] >= q) q = 0;
                else {
                    available -= quotes[j];
                    quotes[j] = 0;
                }
                break;
            }
            quotes[i] = q;
            available += q;
        }
    }

    /// @notice Rebalance to effective capped fixed targets, as liquidity permits.
    /// @dev Known capacity/liquidity limits allow partial progress. Any unexpected
    ///      quote, execution, transfer, or NAV failure reverts the entire call.
    ///      No automatic external execution; only the bound vault may invoke it.
    function rebalance() external onlyVault nonReentrant returns (uint256 withdrawn, uint256 deposited, bool effectiveTargetsMet) {
        Snapshot memory start = _snapshot();
        withdrawn = _withdrawExcess(start);
        deposited = _allocateDeficits(start);
        Snapshot memory finish = _snapshot();
        if (finish.total != start.total) revert UnexpectedNAV();
        effectiveTargetsMet = finish.idle >= start.idleTarget;
        for (uint256 i; i < allocations.length; ++i) {
            if (finish.positions[i] != start.positions[i]) revert UnexpectedPositionDelta(address(allocations[i].adapter));
            if (finish.positions[i] != start.targets[i]) effectiveTargetsMet = false;
        }
        emit Rebalanced(finish.total, finish.idle, withdrawn, deposited, effectiveTargetsMet);
    }

    /// @notice Explicit per-position adjustment for ERC-4626 integer rounding.
    /// @dev Strict ordinary rebalance and shareholder withdrawal paths are unchanged.
    ///      Only the vault may call; the operator sets an absolute raw-unit
    ///      tolerance <= 2. No hidden accounting correction or arbitrary recipient.
    ///      An exit leaves proceeds idle here for subsequent exact vault recall.
    function adjustPosition(uint256 index, uint256 assets, bool invest, uint256 maxDrift)
        external onlyVault nonReentrant returns (uint256 beforeNAV, uint256 afterNAV)
    {
        if (assets == 0 || index >= allocations.length || maxDrift > MAX_ROUNDING_DRIFT) revert InvalidAdjustment();
        Snapshot memory start = _snapshot();
        IYieldAdapter adapter = allocations[index].adapter;
        uint256 beforeIdle = start.idle;
        uint256 expected;
        if (invest) {
            if (start.positions[index] >= start.targets[index] ||
                assets > start.targets[index] - start.positions[index] ||
                beforeIdle < start.idleTarget || assets > beforeIdle - start.idleTarget ||
                assets < adapter.minimumDeposit() || assets > adapter.maxDeposit()) revert InvalidAdjustment();
            expected = start.positions[index] + assets;
            asset.forceApprove(address(adapter), assets);
            adapter.deposit(assets);
            asset.forceApprove(address(adapter), 0);
            if (asset.balanceOf(address(this)) != beforeIdle - assets ||
                asset.allowance(address(this), address(adapter)) != 0) revert UnexpectedAssetDelta();
        } else {
            if (assets > start.positions[index] || assets > adapter.maxWithdraw()) revert InvalidAdjustment();
            expected = start.positions[index] - assets;
            adapter.withdraw(assets);
            if (asset.balanceOf(address(this)) != beforeIdle + assets) revert UnexpectedAssetDelta();
        }
        Snapshot memory finish = _snapshot();
        for (uint256 i; i < allocations.length; ++i) {
            if (i != index && finish.positions[i] != start.positions[i])
                revert UnexpectedPositionDelta(address(allocations[i].adapter));
        }
        if (_distance(finish.positions[index], expected) > maxDrift ||
            _distance(finish.total, start.total) > maxDrift) revert RoundingDriftExceeded();
        if (invest && finish.positions[index] > allocations[index].cap) revert InvalidAdjustment();
        if (invest) positionFlows[address(adapter)].supplied += assets;
        else positionFlows[address(adapter)].recalled += assets;
        emit PositionAdjusted(address(adapter), invest, assets, start.total, finish.total);
        return (start.total, finish.total);
    }

    function _distance(uint256 a, uint256 b) private pure returns (uint256) {
        return a > b ? a - b : b - a;
    }

    function _snapshot() private view returns (Snapshot memory s) {
        uint256 count = allocations.length;
        s.idle = asset.balanceOf(address(this));
        s.total = s.idle;
        s.positions = new uint256[](count);
        s.targets = new uint256[](count);
        for (uint256 i; i < count; ++i) {
            IYieldAdapter adapter = allocations[i].adapter;
            _validateAdapter(adapter);
            s.positions[i] = adapter.totalAssets();
            s.total += s.positions[i];
        }
        s.idleTarget = Math.mulDiv(s.total, idleWeightBps, BPS, Math.Rounding.Ceil);
        for (uint256 i; i < count; ++i) {
            Allocation storage p = allocations[i];
            s.targets[i] = Math.min(Math.mulDiv(s.total, p.weightBps, BPS), p.cap);
        }
    }

    function _withdrawExcess(Snapshot memory s) private returns (uint256 withdrawn) {
        for (uint256 i; i < allocations.length; ++i) {
            if (s.positions[i] <= s.targets[i]) continue;
            IYieldAdapter adapter = allocations[i].adapter;
            uint256 amount = Math.min(s.positions[i] - s.targets[i], adapter.maxWithdraw());
            if (amount == 0) continue;
            _withdrawExact(adapter, amount, s.positions[i]);
            s.positions[i] -= amount;
            withdrawn += amount;
        }
    }

    function _allocateDeficits(Snapshot memory s) private returns (uint256 deposited) {
        uint256 idle = asset.balanceOf(address(this));
        if (idle <= s.idleTarget) return 0;
        uint256 budget = idle - s.idleTarget;
        uint256[] memory demand = new uint256[](allocations.length);
        uint256 totalDemand;
        for (uint256 i; i < allocations.length; ++i) {
            if (s.positions[i] >= s.targets[i]) continue;
            IYieldAdapter adapter = allocations[i].adapter;
            demand[i] = Math.min(s.targets[i] - s.positions[i], adapter.maxDeposit());
            if (demand[i] != 0 && demand[i] < adapter.minimumDeposit()) demand[i] = 0;
            totalDemand += demand[i];
        }
        if (totalDemand == 0) return 0;
        // If cash is scarce, satisfy feasible deficits pro rata, not by list
        // order. Rounding dust and amounts blocked by caps remain idle.
        for (uint256 i; i < allocations.length; ++i) {
            uint256 amount = budget >= totalDemand ? demand[i] : Math.mulDiv(budget, demand[i], totalDemand);
            if (amount == 0) continue;
            IYieldAdapter adapter = allocations[i].adapter;
            // Another allocation may consume shared capacity. Re-read before
            // actual supply and leave infeasible dust/budget idle, never round up.
            amount = Math.min(amount, adapter.maxDeposit());
            if (amount == 0 || amount < adapter.minimumDeposit()) continue;
            _depositExact(adapter, amount, s.positions[i]);
            s.positions[i] += amount;
            deposited += amount;
        }
    }

    function _withdrawExact(IYieldAdapter adapter, uint256 amount, uint256 positionBefore) private {
        if (adapter.totalAssets() != positionBefore) revert UnexpectedPositionDelta(address(adapter));
        uint256 idleBefore = asset.balanceOf(address(this));
        adapter.withdraw(amount);
        uint256 idleAfter = asset.balanceOf(address(this));
        if (idleAfter < idleBefore || idleAfter - idleBefore != amount) revert UnexpectedAssetDelta();
        if (adapter.totalAssets() != positionBefore - amount) revert UnexpectedPositionDelta(address(adapter));
        positionFlows[address(adapter)].recalled += amount;
    }

    function _depositExact(IYieldAdapter adapter, uint256 amount, uint256 positionBefore) private {
        if (adapter.totalAssets() != positionBefore) revert UnexpectedPositionDelta(address(adapter));
        uint256 idleBefore = asset.balanceOf(address(this));
        asset.forceApprove(address(adapter), amount);
        adapter.deposit(amount);
        asset.forceApprove(address(adapter), 0);
        uint256 idleAfter = asset.balanceOf(address(this));
        if (idleAfter > idleBefore || idleBefore - idleAfter != amount || asset.allowance(address(this), address(adapter)) != 0) {
            revert UnexpectedAssetDelta();
        }
        if (adapter.totalAssets() != positionBefore + amount) revert UnexpectedPositionDelta(address(adapter));
        positionFlows[address(adapter)].supplied += amount;
    }

    function _validateAdapter(IYieldAdapter adapter) private view {
        address a = address(adapter);
        if (a.code.length == 0 || a == address(this) || a == vault || a == address(asset) ||
            adapter.asset() != address(asset) || adapter.vault() != address(this)) revert InvalidAdapter(a);
    }

    function _registered(IYieldAdapter adapter) private view returns (bool) {
        for (uint256 i; i < allocations.length; ++i) {
            if (address(allocations[i].adapter) == address(adapter)) return true;
        }
        return false;
    }

    function _checkMovement(uint256 fromBefore, uint256 fromAfter, uint256 toBefore, uint256 toAfter, uint256 amount) private pure {
        if (fromAfter > fromBefore || toAfter < toBefore || fromBefore - fromAfter != amount || toAfter - toBefore != amount) {
            revert UnexpectedAssetDelta();
        }
    }
}
