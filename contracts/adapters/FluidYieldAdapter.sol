// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC20Metadata} from "@openzeppelin/contracts/token/ERC20/extensions/IERC20Metadata.sol";
import {IERC4626} from "@openzeppelin/contracts/interfaces/IERC4626.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {BaseYieldAdapter} from "./BaseYieldAdapter.sol";

struct FluidTokenData {
    address liquidity;
    address lendingFactory;
    address rewardsModel;
    address permit2;
    address rebalancer;
    bool rewardsActive;
    uint256 liquidityBalance;
    uint256 liquidityExchangePrice;
    uint256 tokenExchangePrice;
}

interface IFluidLendingToken is IERC4626 {
    function getData() external view returns (FluidTokenData memory);
    function minDeposit() external view returns (uint256);
    function deposit(uint256 assets, address receiver, uint256 minShares) external returns (uint256);
    function withdraw(uint256 assets, address receiver, address owner, uint256 maxShares) external returns (uint256);
}

interface IFluidLiquidityView {
    function readFromStorage(bytes32 slot) external view returns (uint256);
}

/// @notice Research adapter for a reviewed Fluid Lending fToken with six-decimal underlying.
/// @dev NAV counts actual fToken shares. Liquidity is held in the separate
///      shared Liquidity contract. Bounds use the reviewed Liquidity storage
///      layout; a proxy upgrade must be reviewed before continued operation.
contract FluidYieldAdapter is BaseYieldAdapter {
    using SafeERC20 for IERC20;
    IFluidLendingToken public immutable fluid;
    IFluidLiquidityView public immutable liquidity;
    bytes32 public immutable tokenConfigSlot;
    bytes32 public immutable supplyConfigSlot;


    error InvalidFluid();
    error UnexpectedShares();
    error ZeroShares();
    event FluidDeposited(uint256 assets, uint256 shares);
    event FluidWithdrawn(uint256 assets, uint256 shares);

    constructor(IERC20 asset_, address vault_, IFluidLendingToken fluid_, IFluidLiquidityView liquidity_) BaseYieldAdapter(asset_, vault_) {
        if (address(fluid_).code.length == 0 || address(fluid_) == address(asset_) ||
            address(fluid_) == vault_ || address(fluid_) == address(this) ||
            fluid_.asset() != address(asset_) ||
            IERC20Metadata(address(asset_)).decimals() != 6 || fluid_.decimals() != 6 ||
            address(liquidity_).code.length == 0 || address(liquidity_) == address(fluid_) ||
            address(liquidity_) == address(asset_) || address(liquidity_) == vault_) revert InvalidFluid();
        fluid = fluid_;
        liquidity = liquidity_;
        // Reviewed Fluid Liquidity layout: token config mapping at slot 5,
        // protocol/token nested supply mapping at slot 8.
        tokenConfigSlot = keccak256(abi.encode(address(asset_), uint256(5)));
        supplyConfigSlot = keccak256(abi.encode(address(asset_), keccak256(abi.encode(address(fluid_), uint256(8)))));
        _validate();
        _open(true);
    }

    function _validate() private view {
        FluidTokenData memory d = fluid.getData();
        if (fluid.asset() != asset || fluid.decimals() != 6 || d.liquidity != address(liquidity) ||
            d.liquidityExchangePrice == 0 || d.tokenExchangePrice == 0) revert InvalidFluid();
    }

    function _open(bool supply) private view returns (bool) {
        // Global status occupies the low byte of slot 1 (1 = normal).
        if ((liquidity.readFromStorage(bytes32(uint256(1))) & 255) != 1) return false;
        uint256 tokenPause = liquidity.readFromStorage(tokenConfigSlot) >> 252;
        if ((tokenPause & (supply ? uint256(1) : uint256(2))) != 0) return false;
        uint256 userPause = liquidity.readFromStorage(supplyConfigSlot) >> 254;
        // The legacy bit-255 pause also maps to mode 2 (both directions).
        return userPause != 2 && userPause != (supply ? 3 : 1);
    }

    /// @notice Smallest significant deposit according to the fToken.
    function minimumDeposit() public view override returns (uint256) {
        _validate();
        return Math.max(1, fluid.minDeposit());
    }

    /// @notice Actual external share balance (not an internal deposit counter).
    function positionShares() public view returns (uint256) {
        return fluid.balanceOf(address(this));
    }

    function positionUnits() public view override returns (uint256) { return positionShares(); }

    function liquidityGroup() public view override returns (bytes32) {
        return bytes32(uint256(uint160(address(liquidity))));
    }

    function _totalAssets() internal view override returns (uint256) {
        _validate();
        return IERC20(asset).balanceOf(address(this)) + fluid.convertToAssets(positionShares());
    }

    function _depositCapacity() internal view virtual override returns (uint256) {
        _validate();
        if (!_open(true)) return 0;
        return fluid.maxDeposit(address(this));
    }

    function _liquidAssets() internal view virtual override returns (uint256) {
        uint256 shares = positionShares();
        uint256 cash = IERC20(asset).balanceOf(address(this));
        _validate();
        if (!_open(false)) return cash;
        uint256 protocolAvailable = Math.min(fluid.maxWithdraw(address(this)), IERC20(asset).balanceOf(address(liquidity)));
        return cash + Math.min(protocolAvailable, fluid.previewRedeem(shares));
    }

    function _invest(uint256 assets) internal override {
        IERC20 token = IERC20(asset);
        uint256 beforeShares = positionShares();
        uint256 beforeCash = token.balanceOf(address(this));
        uint256 minShares = fluid.previewDeposit(assets);
        if (minShares == 0) revert ZeroShares();
        token.forceApprove(address(fluid), assets);
        uint256 reported = fluid.deposit(assets, address(this), minShares);
        token.forceApprove(address(fluid), 0);
        uint256 afterShares = positionShares();
        uint256 afterCash = token.balanceOf(address(this));
        if (afterCash > beforeCash || beforeCash - afterCash != assets ||
            token.allowance(address(this), address(fluid)) != 0) revert UnexpectedAssetDelta();
        if (afterShares < beforeShares || afterShares - beforeShares != reported ||
            reported < minShares) revert UnexpectedShares();
        emit FluidDeposited(assets, reported);
    }

    function _divest(uint256 assets) internal override {
        IERC20 token = IERC20(asset);
        uint256 beforeCash = token.balanceOf(address(this));
        if (beforeCash >= assets) return;
        uint256 shortfall = assets - beforeCash;
        uint256 beforeShares = positionShares();
        uint256 maxShares = fluid.previewWithdraw(shortfall);
        uint256 reported = fluid.withdraw(shortfall, address(this), address(this), maxShares);
        uint256 afterCash = token.balanceOf(address(this));
        uint256 afterShares = positionShares();
        if (afterCash < beforeCash || afterCash - beforeCash != shortfall) revert UnexpectedAssetDelta();
        if (reported == 0 || reported > maxShares || afterShares > beforeShares ||
            beforeShares - afterShares != reported) revert UnexpectedShares();
        emit FluidWithdrawn(shortfall, reported);
    }
}
