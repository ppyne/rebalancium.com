// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {ManagedRUSDCVault} from "../ManagedRUSDCVault.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {IYieldAdapter} from "../adapters/IYieldAdapter.sol";

/// @notice Stateless read-only treasury telemetry, for a verified bound vault.
/// @dev No privileges, execution, stored history, rate oracle or fabricated NAV.
///      A failed quote is explicitly unavailable. Never use partial totals for
///      share pricing or automated execution. Only raw underlying units except
///      claim units, shares, weights (bps), block number and timestamp.
contract TreasuryObservatory {
    ManagedRUSDCVault public immutable vault;
    TreasuryManager public immutable manager;
    IERC20 public immutable asset;

    // Overview status bits.
    uint256 public constant MANAGER_NAV_OK = 1;
    uint256 public constant VAULT_NAV_OK = 2;
    uint256 public constant LIQUIDITY_OK = 4;
    uint256 public constant SHARE_VALUE_OK = 8;
    uint256 public constant GROUP_SELECTION_OK = 16;

    // Position status bits (distinct namespace).
    uint256 public constant POSITION_NAV_OK = 1;
    uint256 public constant POSITION_LIQUIDITY_OK = 2;
    uint256 public constant POSITION_CAPACITY_OK = 4;
    uint256 public constant POSITION_MINIMUM_OK = 8;
    uint256 public constant POSITION_GROUP_OK = 16;
    uint256 public constant POSITION_UNITS_OK = 32;
    uint256 public constant POSITION_OPEN_OK = 64;
    uint256 public constant POSITION_PNL_OK = 128;
    uint256 public constant POSITION_TARGET_OK = 256;
    uint256 public constant POSITION_WEIGHT_OK = 512;

    error InvalidBinding();
    error AccountingBusy();

    struct Overview {
        uint256 chainId;
        uint256 blockNumber;
        uint256 timestamp;
        address vaultAddress;
        address managerAddress;
        address underlying;
        address governance;
        address executor;
        address guardian;
        bool paused;
        uint256 configurationNonce;
        uint256 status;
        uint256 vaultIdle;
        uint256 managerIdle;
        uint256 managerNAV;
        uint256 vaultNAV;
        uint256 availableLiquidity;
        uint256 totalShares;
        uint256 oneShareValue;
        uint256 idleTarget;
        uint16 idleWeightBps;
    }

    struct Position {
        address adapter;
        bytes32 liquidityGroup;
        uint256 status;
        uint16 targetWeightBps;
        uint256 currentWeightBps;
        uint256 cap;
        uint256 targetAssets;
        uint256 nav;
        uint256 liquid;
        uint256 automaticLiquidity;
        uint256 minimumDeposit;
        uint256 maxDeposit;
        uint256 externalUnits;
        bool hasPosition;
        uint256 supplied;
        uint256 recalled;
        bool pnlNonnegative;
        uint256 pnlMagnitude;
    }

    constructor(ManagedRUSDCVault vault_) {
        if (address(vault_).code.length == 0) revert InvalidBinding();
        TreasuryManager manager_ = vault_.treasury();
        if (address(manager_).code.length == 0 || manager_.vault() != address(vault_) ||
            address(manager_.asset()) != vault_.asset()) revert InvalidBinding();
        vault = vault_;
        manager = manager_;
        asset = IERC20(vault_.asset());
    }

    /// @notice One block-consistent observation with explicit availability flags.
    /// @dev Known cash/flows/config remain visible during quote outages.
    ///      A busy accounting state is never observable as a settled snapshot.
    function observe() external view returns (Overview memory o, Position[] memory rows) {
        if (vault.accountingInProgress() || manager.accountingInProgress()) revert AccountingBusy();
        o.chainId = block.chainid;
        o.blockNumber = block.number;
        o.timestamp = block.timestamp;
        o.vaultAddress = address(vault);
        o.managerAddress = address(manager);
        o.underlying = address(asset);
        o.governance = vault.operator();
        o.executor = vault.executionOperator();
        o.guardian = vault.guardian();
        o.paused = vault.paused();
        o.configurationNonce = manager.configurationNonce();
        o.vaultIdle = asset.balanceOf(address(vault));
        o.managerIdle = asset.balanceOf(address(manager));
        o.totalShares = vault.totalSupply();
        o.idleWeightBps = manager.idleWeightBps();

        TreasuryManager.Snapshot memory s;
        try manager.snapshot() returns (TreasuryManager.Snapshot memory snap) {
            s = snap;
            o.managerNAV = snap.total;
            o.idleTarget = snap.idleTarget;
            o.status |= MANAGER_NAV_OK;
        } catch {}
        try vault.totalAssets() returns (uint256 nav) {
            o.vaultNAV = nav;
            o.status |= VAULT_NAV_OK;
        } catch {}
        try vault.availableLiquidity() returns (uint256 liquid) {
            o.availableLiquidity = liquid;
            o.status |= LIQUIDITY_OK;
        } catch {}
        try vault.convertToAssets(1e18) returns (uint256 value) {
            o.oneShareValue = value;
            o.status |= SHARE_VALUE_OK;
        } catch {}

        uint256 count = manager.allocationCount();
        rows = new Position[](count);
        for (uint256 i; i < count; ++i) {
            rows[i] = _position(manager.allocation(i));
            if ((o.status & MANAGER_NAV_OK) != 0) {
                rows[i].targetAssets = s.targets[i];
                rows[i].status |= POSITION_TARGET_OK;
                if (o.managerNAV != 0 && (rows[i].status & POSITION_NAV_OK) != 0) {
                    rows[i].currentWeightBps = Math.mulDiv(rows[i].nav, 10000, o.managerNAV);
                    rows[i].status |= POSITION_WEIGHT_OK;
                }
            }
        }
        // Only publish selected group contributions when all relevant quotes
        // are available and the sum agrees with the canonical vault quote.
        if ((o.status & LIQUIDITY_OK) != 0 && _selectGroups(rows, o))
            o.status |= GROUP_SELECTION_OK;
    }

    function _position(TreasuryManager.Allocation memory a) private view returns (Position memory p) {
        IYieldAdapter adapter = a.adapter;
        p.adapter = address(adapter);
        p.targetWeightBps = a.weightBps;
        p.cap = a.cap;
        (p.supplied, p.recalled) = manager.positionFlows(p.adapter);
        try adapter.totalAssets() returns (uint256 value) {
            p.nav = value; p.status |= POSITION_NAV_OK;
            _pnl(p);
        } catch {}
        try adapter.maxWithdraw() returns (uint256 value) {
            p.liquid = value; p.status |= POSITION_LIQUIDITY_OK;
        } catch {}
        try adapter.maxDeposit() returns (uint256 value) {
            p.maxDeposit = value; p.status |= POSITION_CAPACITY_OK;
        } catch {}
        try adapter.minimumDeposit() returns (uint256 value) {
            p.minimumDeposit = value; p.status |= POSITION_MINIMUM_OK;
        } catch {}
        try adapter.liquidityGroup() returns (bytes32 value) {
            if (value != bytes32(0)) { p.liquidityGroup = value; p.status |= POSITION_GROUP_OK; }
        } catch {}
        try adapter.positionUnits() returns (uint256 value) {
            p.externalUnits = value; p.status |= POSITION_UNITS_OK;
        } catch {}
        try adapter.hasPosition() returns (bool value) {
            p.hasPosition = value; p.status |= POSITION_OPEN_OK;
        } catch {}
    }

    function _pnl(Position memory p) private pure {
        // Observed lifetime cash-flow P/L = NAV + recalled - supplied.
        // Avoid signed conversion and additive overflow. Includes donations,
        // protocol gains/losses and realized rounding, not "interest only".
        if (p.supplied >= p.recalled) {
            uint256 net = p.supplied - p.recalled;
            p.pnlNonnegative = p.nav >= net;
            p.pnlMagnitude = p.pnlNonnegative ? p.nav - net : net - p.nav;
        } else {
            uint256 excess = p.recalled - p.supplied;
            if (p.nav > type(uint256).max - excess) return;
            p.pnlNonnegative = true;
            p.pnlMagnitude = p.nav + excess;
        }
        p.status |= POSITION_PNL_OK;
    }

    function _selectGroups(Position[] memory rows, Overview memory o) private pure returns (bool) {
        uint256 required = POSITION_NAV_OK | POSITION_LIQUIDITY_OK | POSITION_GROUP_OK;
        for (uint256 i; i < rows.length; ++i)
            if ((rows[i].status & required) != required) return false;
        uint256 sum = o.vaultIdle + o.managerIdle;
        for (uint256 i; i < rows.length; ++i) {
            uint256 q = Math.min(rows[i].nav, rows[i].liquid);
            for (uint256 j; j < i; ++j) {
                if (rows[j].liquidityGroup != rows[i].liquidityGroup || rows[j].automaticLiquidity == 0) continue;
                if (rows[j].automaticLiquidity >= q) q = 0;
                else {
                    sum -= rows[j].automaticLiquidity;
                    rows[j].automaticLiquidity = 0;
                }
                break;
            }
            if (q > type(uint256).max - sum) {
                for (uint256 j; j < rows.length; ++j) rows[j].automaticLiquidity = 0;
                return false;
            }
            rows[i].automaticLiquidity = q;
            sum += q;
        }
        if (sum == o.availableLiquidity) return true;
        for (uint256 i; i < rows.length; ++i) rows[i].automaticLiquidity = 0;
        return false;
    }
}
