// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC4626} from "@openzeppelin/contracts/interfaces/IERC4626.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {BaseYieldAdapter} from "./BaseYieldAdapter.sol";

/// @notice Experimental adapter for reviewed MetaMorpho V1/V1.1 ERC-4626 vaults.
/// @dev Not compatible with Morpho Vault V2's zero-valued max functions.
///      No force deallocation, rewards, arbitrary recipient or external oracle.
///      The controller must authenticate the external vault and its implementation.
contract MorphoV1YieldAdapter is BaseYieldAdapter {
    using SafeERC20 for IERC20;
    IERC4626 public immutable morpho;

    error InvalidMorpho();
    error UnexpectedShares();
    error ZeroShares();
    event MorphoDeposited(uint256 assets, uint256 shares);
    event MorphoWithdrawn(uint256 assets, uint256 shares);

    constructor(IERC20 asset_, address vault_, IERC4626 morpho_) BaseYieldAdapter(asset_, vault_) {
        if (address(morpho_).code.length == 0 || address(morpho_) == address(asset_) ||
            address(morpho_) == vault_ || address(morpho_) == address(this) ||
            morpho_.asset() != address(asset_)) revert InvalidMorpho();
        morpho = morpho_;
    }

    /// @notice Actual external share balance (not an internal deposit counter).
    function positionShares() public view returns (uint256) {
        return morpho.balanceOf(address(this));
    }

    function minimumDeposit() public view override returns (uint256) {
        return Math.max(1, morpho.previewMint(1));
    }

    function positionUnits() public view override returns (uint256) { return positionShares(); }

    function liquidityGroup() public pure override returns (bytes32) {
        return keccak256("rebalancium.morpho.shared-liquidity");
    }

    function _totalAssets() internal view override returns (uint256) {
        return IERC20(asset).balanceOf(address(this)) + morpho.convertToAssets(positionShares());
    }

    function _depositCapacity() internal view virtual override returns (uint256) {
        return morpho.maxDeposit(address(this));
    }

    function _liquidAssets() internal view virtual override returns (uint256) {
        uint256 shares = positionShares();
        uint256 cash = IERC20(asset).balanceOf(address(this));
        return cash + Math.min(morpho.maxWithdraw(address(this)), morpho.previewRedeem(shares));
    }

    function _invest(uint256 assets) internal override {
        IERC20 token = IERC20(asset);
        uint256 beforeShares = positionShares();
        uint256 beforeCash = token.balanceOf(address(this));
        uint256 minShares = morpho.previewDeposit(assets);
        if (minShares == 0) revert ZeroShares();
        token.forceApprove(address(morpho), assets);
        uint256 reported = morpho.deposit(assets, address(this));
        token.forceApprove(address(morpho), 0);
        uint256 afterShares = positionShares();
        uint256 afterCash = token.balanceOf(address(this));
        if (afterCash > beforeCash || beforeCash - afterCash != assets ||
            token.allowance(address(this), address(morpho)) != 0) revert UnexpectedAssetDelta();
        if (afterShares < beforeShares || afterShares - beforeShares != reported ||
            reported < minShares) revert UnexpectedShares();
        emit MorphoDeposited(assets, reported);
    }

    function _divest(uint256 assets) internal override {
        IERC20 token = IERC20(asset);
        uint256 beforeCash = token.balanceOf(address(this));
        if (beforeCash >= assets) return;
        uint256 shortfall = assets - beforeCash;
        uint256 beforeShares = positionShares();
        uint256 maxShares = morpho.previewWithdraw(shortfall);
        uint256 reported = morpho.withdraw(shortfall, address(this), address(this));
        uint256 afterCash = token.balanceOf(address(this));
        uint256 afterShares = positionShares();
        if (afterCash < beforeCash || afterCash - beforeCash != shortfall) revert UnexpectedAssetDelta();
        if (reported == 0 || reported > maxShares || afterShares > beforeShares ||
            beforeShares - afterShares != reported) revert UnexpectedShares();
        emit MorphoWithdrawn(shortfall, reported);
    }
}
