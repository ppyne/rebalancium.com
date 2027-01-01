// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC4626} from "@openzeppelin/contracts/interfaces/IERC4626.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {MorphoV1YieldAdapter} from "./MorphoV1YieldAdapter.sol";

struct MorphoMarketParams {
    address loanToken;
    address collateralToken;
    address oracle;
    address irm;
    uint256 lltv;
}

/// @dev Minimal independently declared read interfaces for reviewed deployments.
interface IMorphoVaultV2 is IERC4626 {
    function liquidityAdapter() external view returns (address);
    function liquidityData() external view returns (bytes memory);
    function isAdapter(address) external view returns (bool);
    function allocation(bytes32) external view returns (uint256);
    function absoluteCap(bytes32) external view returns (uint256);
    function relativeCap(bytes32) external view returns (uint256);
    function firstTotalAssets() external view returns (uint256);
    function canReceiveShares(address) external view returns (bool);
    function canSendShares(address) external view returns (bool);
    function canSendAssets(address) external view returns (bool);
    function canReceiveAssets(address) external view returns (bool);
}

interface IMorphoBlueLiquidityAdapter {
    function parentVault() external view returns (address);
    function asset() external view returns (address);
    function morpho() external view returns (address);
    function adaptiveCurveIrm() external view returns (address);
    function adapterId() external view returns (bytes32);
    function expectedSupplyAssets(bytes32) external view returns (uint256);
    function ids(MorphoMarketParams calldata) external view returns (bytes32[] memory);
}

interface IMorphoBlueMarket {
    function market(bytes32) external view returns (uint128 supplyAssets, uint128 supplyShares,
        uint128 borrowAssets, uint128 borrowShares, uint128 lastUpdate, uint128 fee);
}

/// @notice Research adapter for V2 vaults with a reviewed Morpho Blue liquidity adapter.
/// @dev Reuses exact ERC-4626 token/share execution, not V1 max functions.
///      No forceDeallocate, reward handling, arbitrary routes or external price oracle.
///      The caller must independently verify all deployments. Configuration changes
///      to an unreviewed route deliberately disable investment and market liquidation.
contract MorphoV2YieldAdapter is MorphoV1YieldAdapter {
    uint256 private constant WAD = 1e18;
    uint256 private constant CAP_MARGIN = 2; // raw asset units, conservative cap headroom
    IMorphoVaultV2 public immutable v2;
    address public immutable reviewedLiquidityAdapter;
    bytes32 public immutable reviewedLiquidityCodeHash;
    IMorphoBlueMarket public immutable blue;
    address public immutable adaptiveCurveIrm;
    bytes32 public immutable blueCodeHash;
    error InvalidLiquidityRoute();

    struct Route {
        bool supported;
        bytes32 marketId;
        bytes32[3] ids;
        uint256 expected;
        uint256 recorded;
        uint256 supply;
        uint256 available;
    }

    /// @param reviewedAdapter Exact independently checked market adapter, or zero for idle-only.
    constructor(IERC20 asset_, address manager_, IMorphoVaultV2 vault_, address reviewedAdapter)
        MorphoV1YieldAdapter(asset_, manager_, vault_)
    {
        if (vault_.liquidityAdapter() != reviewedAdapter) revert InvalidLiquidityRoute();
        v2 = vault_;
        reviewedLiquidityAdapter = reviewedAdapter;
        reviewedLiquidityCodeHash = reviewedAdapter.codehash;
        if (reviewedAdapter != address(0)) {
            IMorphoBlueLiquidityAdapter route = IMorphoBlueLiquidityAdapter(reviewedAdapter);
            if (reviewedAdapter.code.length == 0 || !vault_.isAdapter(reviewedAdapter) ||
                route.parentVault() != address(vault_) || route.asset() != address(asset_))
                revert InvalidLiquidityRoute();
            address core = route.morpho();
            address irm = route.adaptiveCurveIrm();
            if (core.code.length == 0 || irm.code.length == 0) revert InvalidLiquidityRoute();
            blue = IMorphoBlueMarket(core);
            blueCodeHash = core.codehash;
            adaptiveCurveIrm = irm;
        }
    }

    /// @notice Independent V2 route/cap calculation; unknown routes are not traversed.
    function _route() private view returns (Route memory r) {
        address current = v2.liquidityAdapter();
        if (current == address(0) || current != reviewedLiquidityAdapter ||
            current.codehash != reviewedLiquidityCodeHash || address(blue).codehash != blueCodeHash ||
            !v2.isAdapter(current)) return r;
        bytes memory data = v2.liquidityData();
        if (data.length != 160) return r;
        MorphoMarketParams memory p = abi.decode(data, (MorphoMarketParams));
        if (p.loanToken != asset || p.irm != adaptiveCurveIrm) return r;
        r.marketId = keccak256(abi.encode(p));
        IMorphoBlueLiquidityAdapter route = IMorphoBlueLiquidityAdapter(current);
        bytes32[] memory ids = route.ids(p);
        if (ids.length != 3 || ids[0] != route.adapterId() ||
            ids[1] != keccak256(abi.encode("collateralToken", p.collateralToken)) ||
            ids[2] != keccak256(abi.encode("this/marketParams", current, p)) ||
            ids[0] == ids[1] || ids[0] == ids[2] || ids[1] == ids[2]) return r;
        (uint128 supply, uint128 shares, uint128 borrow,, uint128 lastUpdate,) = blue.market(r.marketId);
        if (lastUpdate == 0 || supply < borrow || shares == 0) return r;
        r.ids = [ids[0], ids[1], ids[2]];
        r.recorded = v2.allocation(ids[2]);
        r.expected = route.expectedSupplyAssets(r.marketId);
        r.supply = supply;
        // Interest accrual increases supply and borrow together; use stored
        // supply minus borrow, also capped by cash in the Blue contract.
        r.available = Math.min(uint256(supply) - borrow, IERC20(asset).balanceOf(address(blue)));
        r.supported = true;
    }

    function _depositCapacity() internal view override returns (uint256) {
        if (!v2.canReceiveShares(address(this)) || !v2.canSendAssets(address(this))) return 0;
        uint256 nav = v2.totalAssets();
        if (nav >= type(uint128).max) return 0;
        uint256 capacity = type(uint128).max - nav;
        if (v2.liquidityAdapter() == address(0)) return capacity;
        Route memory r = _route();
        if (!r.supported) return 0;
        uint256 first = v2.firstTotalAssets();
        uint256 denominator = first == 0 ? nav : Math.min(nav, first);
        uint256 growth = r.expected > r.recorded ? r.expected - r.recorded : 0;
        capacity = Math.min(capacity, type(uint128).max - r.supply);
        for (uint256 i; i < 3; ++i) {
            uint256 allocated = v2.allocation(r.ids[i]);
            uint256 absolute = v2.absoluteCap(r.ids[i]);
            uint256 relative = v2.relativeCap(r.ids[i]);
            if (relative > WAD || absolute == 0) return 0;
            uint256 limit = relative == WAD ? absolute : Math.min(absolute, Math.mulDiv(denominator, relative, WAD));
            if (allocated >= limit || growth >= limit - allocated) return 0;
            capacity = Math.min(capacity, limit - allocated - growth);
        }
        // Do not assume unrealized losses free cap space; leave small raw-unit headroom.
        return capacity > CAP_MARGIN ? capacity - CAP_MARGIN : 0;
    }

    function _liquidAssets() internal view override returns (uint256) {
        uint256 cash = IERC20(asset).balanceOf(address(this));
        if (!v2.canSendShares(address(this)) || !v2.canReceiveAssets(address(this))) return cash;
        uint256 claim = morpho.previewRedeem(positionShares());
        uint256 idle = IERC20(asset).balanceOf(address(v2));
        if (idle >= claim) return cash + claim;
        Route memory r = _route();
        if (!r.supported || r.recorded == 0) return cash + idle;
        // A deallocation updates every cap id. Restrict to a positive
        // recorded allocation and actual position/cash, never other markets.
        uint256 marketLiquid = Math.min(r.expected, r.available);
        for (uint256 i; i < 3; ++i) {
            uint256 recorded = v2.allocation(r.ids[i]);
            if (recorded < r.recorded) return cash + idle;
        }
        // No arithmetic overflows even if claim is less than available reserves.
        return cash + idle + Math.min(claim - idle, marketLiquid);
    }
}
