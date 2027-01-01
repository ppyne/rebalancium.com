// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC20Metadata} from "@openzeppelin/contracts/token/ERC20/extensions/IERC20Metadata.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {BaseYieldAdapter} from "./BaseYieldAdapter.sol";

struct CometTotalsBasic {
    uint64 baseSupplyIndex;
    uint64 baseBorrowIndex;
    uint64 trackingSupplyIndex;
    uint64 trackingBorrowIndex;
    uint104 totalSupplyBase;
    uint104 totalBorrowBase;
    uint40 lastAccrualTime;
    uint8 pauseFlags;
}

interface ICompoundV3Comet {
    function baseToken() external view returns (address);
    function decimals() external view returns (uint8);
    function baseIndexScale() external view returns (uint64);
    function balanceOf(address account) external view returns (uint256);
    function borrowBalanceOf(address account) external view returns (uint256);
    function userBasic(address account) external view returns (int104, uint64, uint64, uint16, uint8);
    function totalsBasic() external view returns (CometTotalsBasic memory);
    function isSupplyPaused() external view returns (bool);
    function isWithdrawPaused() external view returns (bool);
    function supply(address asset, uint256 amount) external;
    function withdraw(address asset, uint256 amount) external;
}

/// @notice Research-only supply of the six-decimal base asset to a reviewed Comet market.
/// @dev Not a collateral adapter. No borrowing, delegation, rewards or arbitrary
///      recipient. A Comet withdrawal can borrow; enforce the positive claim
///      and signed principal before and after each operation. The immutable
///      market address does not authenticate future proxy implementations.
contract CompoundV3YieldAdapter is BaseYieldAdapter {
    using SafeERC20 for IERC20;
    uint256 private constant MAX_ROUNDING = 2;
    uint64 private constant INDEX_SCALE = 1e15;
    ICompoundV3Comet public immutable comet;

    error InvalidMarket();
    error UnexpectedPrincipalDelta();
    error DebtDetected();

    event CompoundSupplied(uint256 assets, uint256 principalIncrease);
    event CompoundWithdrawn(uint256 assets, uint256 principalDecrease);

    constructor(IERC20 asset_, address manager_, ICompoundV3Comet comet_)
        BaseYieldAdapter(asset_, manager_)
    {
        if (address(comet_).code.length == 0 || address(comet_) == address(asset_) ||
            address(comet_) == manager_ || address(comet_) == address(this))
            revert InvalidMarket();
        comet = comet_;
        _validateMarket();
        _principal();
        _totals();
    }

    function _validateMarket() private view {
        if (comet.baseToken() != asset || comet.decimals() != 6 ||
            IERC20Metadata(asset).decimals() != 6 || comet.baseIndexScale() != INDEX_SCALE)
            revert InvalidMarket();
    }

    function _totals() private view returns (CometTotalsBasic memory t) {
        t = comet.totalsBasic();
        if (t.baseSupplyIndex < INDEX_SCALE || t.baseBorrowIndex < INDEX_SCALE)
            revert InvalidMarket();
    }

    function _principal() private view returns (uint256) {
        (int104 principal,,,,) = comet.userBasic(address(this));
        // A sufficiently small negative principal might otherwise appear as
        // zero due to nominal rounding. Check the signed principal directly.
        if (principal < 0 || comet.borrowBalanceOf(address(this)) != 0) revert DebtDetected();
        return uint256(uint104(principal));
    }

    /// @notice Actual nonnegative indexed base principal (not a deposit counter).
    function positionPrincipal() public view returns (uint256) {
        _validateMarket();
        return _principal();
    }

    function positionUnits() public view override returns (uint256) { return positionPrincipal(); }

    function liquidityGroup() public view override returns (bytes32) {
        return bytes32(uint256(uint160(address(comet))));
    }

    function _totalAssets() internal view override returns (uint256) {
        positionPrincipal();
        return IERC20(asset).balanceOf(address(this)) + comet.balanceOf(address(this));
    }

    function _depositCapacity() internal view override returns (uint256) {
        uint256 principal = positionPrincipal();
        CometTotalsBasic memory t = _totals();
        if (comet.isSupplyPaused()) return 0;
        // Base supply has no collateral supplyCap. At index >= scale the
        // principal increase cannot exceed raw assets; use conservative
        // headroom in the signed account and unsigned aggregate fields.
        return Math.min(uint256(uint104(type(int104).max)) - principal,
            uint256(type(uint104).max) - t.totalSupplyBase);
    }

    function _liquidAssets() internal view override returns (uint256) {
        positionPrincipal();
        uint256 cash = IERC20(asset).balanceOf(address(this));
        if (comet.isWithdrawPaused()) return cash;
        return cash + Math.min(comet.balanceOf(address(this)), IERC20(asset).balanceOf(address(comet)));
    }

    function _invest(uint256 assets) internal override {
        IERC20 token = IERC20(asset);
        uint256 beforeCash = token.balanceOf(address(this));
        uint256 beforePrincipal = positionPrincipal();
        uint256 beforeNominal = comet.balanceOf(address(this));
        token.forceApprove(address(comet), assets);
        comet.supply(asset, assets);
        token.forceApprove(address(comet), 0);
        uint256 afterPrincipal = positionPrincipal();
        uint256 afterNominal = comet.balanceOf(address(this));
        uint256 afterCash = token.balanceOf(address(this));
        if (afterCash > beforeCash || beforeCash - afterCash != assets ||
            token.allowance(address(this), address(comet)) != 0) revert UnexpectedAssetDelta();
        if (afterPrincipal <= beforePrincipal || afterNominal < beforeNominal ||
            _distance(afterNominal - beforeNominal, assets) > MAX_ROUNDING)
            revert UnexpectedPrincipalDelta();
        emit CompoundSupplied(assets, afterPrincipal - beforePrincipal);
    }

    function _divest(uint256 assets) internal override {
        IERC20 token = IERC20(asset);
        uint256 beforeCash = token.balanceOf(address(this));
        if (beforeCash >= assets) return;
        uint256 shortfall = assets - beforeCash;
        uint256 beforePrincipal = positionPrincipal();
        uint256 beforeNominal = comet.balanceOf(address(this));
        // Explicitly exclude the Comet borrow path, even if collateral
        // has been sent to this adapter without its consent.
        if (shortfall > beforeNominal) revert DebtDetected();
        comet.withdraw(asset, shortfall);
        uint256 afterPrincipal = positionPrincipal();
        uint256 afterNominal = comet.balanceOf(address(this));
        uint256 afterCash = token.balanceOf(address(this));
        if (afterCash < beforeCash || afterCash - beforeCash != shortfall)
            revert UnexpectedAssetDelta();
        if (afterPrincipal >= beforePrincipal || afterNominal > beforeNominal ||
            _distance(beforeNominal - afterNominal, shortfall) > MAX_ROUNDING)
            revert UnexpectedPrincipalDelta();
        emit CompoundWithdrawn(shortfall, beforePrincipal - afterPrincipal);
    }

    function _distance(uint256 a, uint256 b) private pure returns (uint256) {
        return a > b ? a - b : b - a;
    }
}
