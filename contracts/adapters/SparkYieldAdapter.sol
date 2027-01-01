// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC4626} from "@openzeppelin/contracts/interfaces/IERC4626.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {BaseYieldAdapter} from "./BaseYieldAdapter.sol";

interface ISparkUSDCVault is IERC4626 {
    function deposit(uint256 assets, address receiver, uint256 minShares, uint16 referral) external returns (uint256);
    function withdraw(uint256 assets, address receiver, address owner, uint256 maxShares) external returns (uint256);
}

/// @notice Spark Savings V1 sUSDC adapter for a reviewed synchronous USDC vault.
/// @dev The vault values sUSDC via its PSM rate provider; the PSM inventory
///      constrains entry/exit. No direct PSM swap, USDS custody or reward claim.
///      Authenticate the proxy, implementation, PSM and rate provider before use.
contract SparkYieldAdapter is BaseYieldAdapter {
    using SafeERC20 for IERC20;
    ISparkUSDCVault public immutable spark;

    error InvalidSpark();
    error UnexpectedShares();
    error ZeroShares();
    event SparkDeposited(uint256 assets, uint256 shares);
    event SparkWithdrawn(uint256 assets, uint256 shares);

    constructor(IERC20 asset_, address vault_, ISparkUSDCVault spark_) BaseYieldAdapter(asset_, vault_) {
        if (address(spark_).code.length == 0 || address(spark_) == address(asset_) ||
            address(spark_) == vault_ || address(spark_) == address(this) ||
            spark_.asset() != address(asset_)) revert InvalidSpark();
        spark = spark_;
    }

    /// @notice Actual external share balance (not an internal deposit counter).
    function positionShares() public view returns (uint256) {
        return spark.balanceOf(address(this));
    }

    function minimumDeposit() public view override returns (uint256) {
        return Math.max(1, spark.previewMint(1));
    }

    function positionUnits() public view override returns (uint256) { return positionShares(); }

    function liquidityGroup() public pure override returns (bytes32) {
        return keccak256("rebalancium.spark.shared-liquidity");
    }

    function _totalAssets() internal view override returns (uint256) {
        return IERC20(asset).balanceOf(address(this)) + spark.convertToAssets(positionShares());
    }

    function _depositCapacity() internal view virtual override returns (uint256) {
        return spark.maxDeposit(address(this));
    }

    function _liquidAssets() internal view virtual override returns (uint256) {
        uint256 shares = positionShares();
        uint256 cash = IERC20(asset).balanceOf(address(this));
        return cash + Math.min(spark.maxWithdraw(address(this)), spark.previewRedeem(shares));
    }

    function _invest(uint256 assets) internal override {
        IERC20 token = IERC20(asset);
        uint256 beforeShares = positionShares();
        uint256 beforeCash = token.balanceOf(address(this));
        uint256 minShares = spark.previewDeposit(assets);
        if (minShares == 0) revert ZeroShares();
        token.forceApprove(address(spark), assets);
        uint256 reported = spark.deposit(assets, address(this), minShares, 0);
        token.forceApprove(address(spark), 0);
        uint256 afterShares = positionShares();
        uint256 afterCash = token.balanceOf(address(this));
        if (afterCash > beforeCash || beforeCash - afterCash != assets ||
            token.allowance(address(this), address(spark)) != 0) revert UnexpectedAssetDelta();
        if (afterShares < beforeShares || afterShares - beforeShares != reported ||
            reported < minShares) revert UnexpectedShares();
        emit SparkDeposited(assets, reported);
    }

    function _divest(uint256 assets) internal override {
        IERC20 token = IERC20(asset);
        uint256 beforeCash = token.balanceOf(address(this));
        if (beforeCash >= assets) return;
        uint256 shortfall = assets - beforeCash;
        uint256 beforeShares = positionShares();
        uint256 maxShares = spark.previewWithdraw(shortfall);
        uint256 reported = spark.withdraw(shortfall, address(this), address(this), maxShares);
        uint256 afterCash = token.balanceOf(address(this));
        uint256 afterShares = positionShares();
        if (afterCash < beforeCash || afterCash - beforeCash != shortfall) revert UnexpectedAssetDelta();
        if (reported == 0 || reported > maxShares || afterShares > beforeShares ||
            beforeShares - afterShares != reported) revert UnexpectedShares();
        emit SparkWithdrawn(shortfall, reported);
    }
}
