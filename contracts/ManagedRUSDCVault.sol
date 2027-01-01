// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {RUSDCVault} from "./RUSDCVault.sol";
import {TreasuryManager} from "./treasury/TreasuryManager.sol";

/// @notice Experimental integrated ERC-4626 vault. Local mocks/testnet only.
/// @dev The old accounting-only vault and unrelated bookkeeping rUSDC remain
///      distinct contracts. An immutable operator binds one empty manager
///      after deployment and authorizes investment actions, never withdrawals
///      to arbitrary recipients. No upgrade or admin share mint. Not audited.
contract ManagedRUSDCVault is RUSDCVault, ReentrancyGuard {
    using SafeERC20 for IERC20;

    uint256 private constant OFFSET = 1e12;
    // Immutable governance authority (legacy getter name retained).
    address public immutable operator;
    address public executionOperator;
    address public guardian;
    TreasuryManager public treasury;
    bool public paused;
    bool private accountingBusy;

    error InvalidOperator();
    error RolesRequirePause();
    error UnauthorizedOperator();
    error InvalidTreasury();
    error TreasuryAlreadyBound();
    error TreasuryNotBound();
    error VaultPaused();
    error AccountingBusy();
    error InsolventShares();
    error InvalidReceiver();
    error UnexpectedAssetDelta();
    error UnexpectedNAV();
    error ExpiredTransaction();
    error MinimumOutputNotMet();
    error InvalidCheckedAmount();

    event ExecutionOperatorChanged(address indexed previous, address indexed current);
    event GuardianChanged(address indexed previous, address indexed current);
    event TreasuryBound(address indexed treasury);
    event PauseChanged(bool paused);
    event TreasuryFunded(uint256 assets);
    event TreasuryRecalled(uint256 assets);
    event TreasuryIdleRecovered(uint256 assets);
    event TreasuryRebalanced(uint256 withdrawn, uint256 deposited, bool effectiveTargetsMet);

    constructor(IERC20 asset_, address operator_) RUSDCVault(asset_) {
        if (operator_ == address(0) || operator_ == address(this)) revert InvalidOperator();
        operator = operator_;
        executionOperator = operator_;
    }

    modifier onlyOperator() {
        if (msg.sender != operator) revert UnauthorizedOperator();
        _;
    }

    modifier onlyExecution() {
        if (msg.sender != executionOperator) revert UnauthorizedOperator();
        _;
    }

    modifier onlyRecovery() {
        if (msg.sender != operator && msg.sender != executionOperator &&
            !(paused && msg.sender == guardian)) revert UnauthorizedOperator();
        _;
    }

    /// @notice Governance rotates or disables execution while paused (or before binding).
    function setExecutionOperator(address next) external onlyOperator nonReentrant {
        if (address(treasury) != address(0) && !paused) revert RolesRequirePause();
        if (next == address(this) || (next != address(0) && next == guardian)) revert InvalidOperator();
        emit ExecutionOperatorChanged(executionOperator, next);
        executionOperator = next;
    }

    /// @notice Guardian can pause and recover idle only; zero disables this role.
    function setGuardian(address next) external onlyOperator nonReentrant {
        if (address(treasury) != address(0) && !paused) revert RolesRequirePause();
        if (next == address(this) || (next != address(0) && (next == operator || next == executionOperator)))
            revert InvalidOperator();
        emit GuardianChanged(guardian, next);
        guardian = next;
    }

    function accountingInProgress() external view returns (bool) { return accountingBusy || _reentrancyGuardEntered(); }

    /// @notice Bind exactly once, before issuing shares, to a freshly deployed
    ///         manager that identifies this vault and the same underlying asset.
    /// @dev Identity checks are not source-code authentication. Operator must
    ///      verify the deployment and exact trusted code before binding.
    function bindTreasury(TreasuryManager manager) external onlyOperator nonReentrant {
        if (address(treasury) != address(0)) revert TreasuryAlreadyBound();
        if (address(manager).code.length == 0 || address(manager) == address(this) ||
            address(manager.asset()) != asset() || manager.vault() != address(this) ||
            manager.allocationCount() != 0 || manager.idleWeightBps() != 10_000 ||
            manager.totalAssets() != 0 || totalSupply() != 0) revert InvalidTreasury();
        treasury = manager;
        emit TreasuryBound(address(manager));
    }

    /// @notice Pause new share issuance and investment operations, not exits.
    function setPaused(bool value) external nonReentrant {
        if (msg.sender != operator && !(value && msg.sender == guardian)) revert UnauthorizedOperator();
        // Unpause only when bound accounting and liquidity can be quoted.
        if (!value && address(treasury) != address(0)) treasury.liquiditySnapshot();
        paused = value;
        emit PauseChanged(value);
    }

    function configureTreasury(TreasuryManager.Allocation[] calldata next, uint16 idleBps) external onlyOperator nonReentrant {
        _requireTreasury();
        uint256 beforeNAV = _nav();
        accountingBusy = true;
        treasury.configure(next, idleBps);
        if (_nav() != beforeNAV) revert UnexpectedNAV();
        accountingBusy = false;
    }

    /// @notice Move idle underlying to the bound manager, without issuing shares.
    function fundTreasury(uint256 assets) external onlyExecution nonReentrant {
        _requireTreasury();
        if (paused) revert VaultPaused();
        uint256 beforeNAV = _nav();
        IERC20 token = IERC20(asset());
        uint256 beforeIdle = token.balanceOf(address(this));
        accountingBusy = true;
        token.forceApprove(address(treasury), assets);
        treasury.fund(assets);
        token.forceApprove(address(treasury), 0);
        uint256 afterIdle = token.balanceOf(address(this));
        if (afterIdle > beforeIdle || beforeIdle - afterIdle != assets || token.allowance(address(this), address(treasury)) != 0) {
            revert UnexpectedAssetDelta();
        }
        if (_nav() != beforeNAV) revert UnexpectedNAV();
        accountingBusy = false;
        emit TreasuryFunded(assets);
    }

    /// @notice Explicit operator rebalance; deposits never call protocols automatically.
    function rebalanceTreasury() external onlyExecution nonReentrant returns (uint256 withdrawn, uint256 deposited, bool effectiveTargetsMet) {
        _requireTreasury();
        if (paused) revert VaultPaused();
        uint256 beforeNAV = _nav();
        accountingBusy = true;
        (withdrawn, deposited, effectiveTargetsMet) = treasury.rebalance();
        if (_nav() != beforeNAV) revert UnexpectedNAV();
        accountingBusy = false;
        emit TreasuryRebalanced(withdrawn, deposited, effectiveTargetsMet);
    }

    /// @notice Operator-only explicit small-rounding adjustment; exits allowed paused.
    /// @dev Manager enforces raw-unit bound, caps, cash and registry. The measured
    ///      NAV change is reflected immediately in share value, never hidden.
    function adjustTreasuryPosition(uint256 index, uint256 assets, bool invest, uint256 maxDrift)
        external nonReentrant
    {
        _requireTreasury();
        if (msg.sender != executionOperator && !(paused && !invest && msg.sender == operator)) revert UnauthorizedOperator();
        if (invest && paused) revert VaultPaused();
        uint256 beforeNAV = _nav();
        uint256 idle = IERC20(asset()).balanceOf(address(this));
        accountingBusy = true;
        (uint256 beforeManager, uint256 afterManager) = treasury.adjustPosition(index, assets, invest, maxDrift);
        if (beforeNAV != idle + beforeManager || IERC20(asset()).balanceOf(address(this)) != idle ||
            _nav() != idle + afterManager) revert UnexpectedNAV();
        accountingBusy = false;
    }

    /// @notice Recall exact available liquidity to this vault. Also permitted paused.
    function recallTreasuryLiquidity(uint256 assets) external nonReentrant {
        if (msg.sender != executionOperator && msg.sender != operator) revert UnauthorizedOperator();
        _requireTreasury();
        uint256 beforeNAV = _nav();
        accountingBusy = true;
        _recall(assets);
        if (_nav() != beforeNAV) revert UnexpectedNAV();
        accountingBusy = false;
        emit TreasuryRecalled(assets);
    }

    /// @notice Emergency idle cash recovery even when any adapter NAV is unavailable.
    /// @dev No share issuance or redemption; only exact manager-idle to vault transfer.
    function recoverTreasuryIdle(uint256 assets) external onlyRecovery nonReentrant {
        _requireTreasury();
        IERC20 token = IERC20(asset());
        uint256 beforeManager = token.balanceOf(address(treasury));
        uint256 beforeVault = token.balanceOf(address(this));
        accountingBusy = true;
        treasury.returnIdle(assets);
        _checkMovement(beforeManager, token.balanceOf(address(treasury)), beforeVault, token.balanceOf(address(this)), assets);
        accountingBusy = false;
        emit TreasuryIdleRecovered(assets);
    }

    /// @notice Vault idle plus manager idle/position NAV, each counted exactly once.
    /// @dev Fail closed rather than substitute zero or a stale NAV if an adapter fails.
    ///      A quote fault therefore intentionally limits ERC-4626 availability.
    function totalAssets() public view override returns (uint256) {
        if (accountingBusy) revert AccountingBusy();
        return _nav();
    }

    function _nav() private view returns (uint256) {
        uint256 idle = IERC20(asset()).balanceOf(address(this));
        return address(treasury) == address(0) ? idle : idle + treasury.totalAssets();
    }

    /// @notice Conservative liquid backing; unavailable quotes revert, not zero NAV.
    function availableLiquidity() external view returns (uint256) {
        if (accountingBusy) revert AccountingBusy();
        _requireTreasury();
        (, uint256 liquid) = treasury.liquiditySnapshot();
        return IERC20(asset()).balanceOf(address(this)) + liquid;
    }

    // Limits are deliberately conservative and do not revert when the bound
    // manager's NAV/liquidity quote fails. Previews still require real NAV.
    function _tryLiquidState() private view returns (bool ok, uint256 nav, uint256 liquid) {
        if (accountingBusy || address(treasury) == address(0)) return (false, 0, 0);
        uint256 idle;
        try IERC20(asset()).balanceOf(address(this)) returns (uint256 balance) { idle = balance; }
        catch { return (false, 0, 0); }
        try treasury.liquiditySnapshot() returns (uint256 value, uint256 available) {
            if (available > value || value >= type(uint256).max - idle || totalSupply() > type(uint256).max - OFFSET) {
                return (false, 0, 0);
            }
            return (true, idle + value, idle + available);
        } catch { return (false, 0, 0); }
    }

    function maxDeposit(address) public view override returns (uint256) {
        (bool ok, uint256 nav,) = _tryLiquidState();
        if (!ok || paused || (nav == 0 && totalSupply() != 0)) return 0;
        return type(uint256).max;
    }
    function maxMint(address receiver) public view override returns (uint256) { return maxDeposit(receiver); }

    function maxWithdraw(address owner) public view override returns (uint256) {
        (bool ok, uint256 nav, uint256 liquid) = _tryLiquidState();
        if (!ok) return 0;
        uint256 entitlement = Math.mulDiv(balanceOf(owner), nav + 1, totalSupply() + OFFSET);
        return Math.min(entitlement, liquid);
    }
    function maxRedeem(address owner) public view override returns (uint256) {
        (bool ok, uint256 nav, uint256 liquid) = _tryLiquidState();
        if (!ok) return 0;
        uint256 shares = balanceOf(owner);
        if (Math.mulDiv(shares, nav + 1, totalSupply() + OFFSET) <= liquid) return shares;
        // Round down conservatively: never claim shares whose redemption exceeds liquid backing.
        return Math.min(shares, Math.mulDiv(liquid, totalSupply() + OFFSET, nav + 1));
    }

    function deposit(uint256 assets, address receiver) public override nonReentrant returns (uint256) { return super.deposit(assets, receiver); }
    function mint(uint256 shares, address receiver) public override nonReentrant returns (uint256) { return super.mint(shares, receiver); }
    function withdraw(uint256 assets, address receiver, address owner) public override nonReentrant returns (uint256) { return super.withdraw(assets, receiver, owner); }
    function redeem(uint256 shares, address receiver, address owner) public override nonReentrant returns (uint256) { return super.redeem(shares, receiver, owner); }

    /// @notice Version marker for clients requiring atomic minimum-output protection.
    function checkedOperationsVersion() external pure returns (uint256) { return 1; }

    /// @notice Deposit exact assets and receive at least minShares, only to the caller.
    /// @dev The existing ERC-4626 deposit accounting and reentrancy guard are preserved.
    function depositChecked(uint256 assets, uint256 minShares, uint256 deadline) external nonReentrant returns (uint256 shares) {
        if (block.timestamp > deadline) revert ExpiredTransaction();
        if (assets == 0 || minShares == 0) revert InvalidCheckedAmount();
        shares = super.deposit(assets, msg.sender);
        if (shares < minShares) revert MinimumOutputNotMet();
    }

    /// @notice Redeem caller-owned shares for at least minAssets, only to the caller.
    /// @dev The existing ERC-4626 liquidity limits and exact recall are preserved.
    function redeemChecked(uint256 shares, uint256 minAssets, uint256 deadline) external nonReentrant returns (uint256 assets) {
        if (block.timestamp > deadline) revert ExpiredTransaction();
        if (shares == 0 || minAssets == 0) revert InvalidCheckedAmount();
        assets = super.redeem(shares, msg.sender, msg.sender);
        if (assets < minAssets) revert MinimumOutputNotMet();
    }

    function _deposit(address caller, address receiver, uint256 assets, uint256 shares) internal override {
        _requireTreasury();
        if (paused) revert VaultPaused();
        uint256 beforeNAV = _nav();
        if (beforeNAV == 0 && totalSupply() != 0) revert InsolventShares();
        IERC20 token = IERC20(asset());
        uint256 beforeCaller = token.balanceOf(caller);
        uint256 beforeIdle = token.balanceOf(address(this));
        accountingBusy = true;
        super._deposit(caller, receiver, assets, shares);
        _checkMovement(beforeCaller, token.balanceOf(caller), beforeIdle, token.balanceOf(address(this)), assets);
        if (_nav() != beforeNAV + assets) revert UnexpectedNAV();
        accountingBusy = false;
    }

    function _withdraw(address caller, address receiver, address owner, uint256 assets, uint256 shares) internal override {
        _requireTreasury();
        if (receiver == address(0) || receiver == address(this) || receiver == address(treasury)) revert InvalidReceiver();
        if (caller != owner && allowance(owner, caller) < shares) revert ERC20InsufficientAllowance(caller, allowance(owner, caller), shares);
        uint256 beforeNAV = _nav();
        IERC20 token = IERC20(asset());
        accountingBusy = true;
        uint256 idle = token.balanceOf(address(this));
        if (assets > idle) _recall(assets - idle);
        uint256 beforeIdle = token.balanceOf(address(this));
        uint256 beforeReceiver = token.balanceOf(receiver);
        super._withdraw(caller, receiver, owner, assets, shares);
        _checkMovement(beforeIdle, token.balanceOf(address(this)), beforeReceiver, token.balanceOf(receiver), assets);
        if (_nav() != beforeNAV - assets) revert UnexpectedNAV();
        accountingBusy = false;
    }

    function _recall(uint256 assets) private {
        IERC20 token = IERC20(asset());
        uint256 beforeIdle = token.balanceOf(address(this));
        treasury.returnLiquidity(assets);
        uint256 afterIdle = token.balanceOf(address(this));
        if (afterIdle < beforeIdle || afterIdle - beforeIdle != assets) revert UnexpectedAssetDelta();
    }
    function _requireTreasury() private view { if (address(treasury) == address(0)) revert TreasuryNotBound(); }
    function _checkMovement(uint256 fromBefore, uint256 fromAfter, uint256 toBefore, uint256 toAfter, uint256 assets) private pure {
        if (fromAfter > fromBefore || toAfter < toBefore || fromBefore - fromAfter != assets || toAfter - toBefore != assets) revert UnexpectedAssetDelta();
    }
}
