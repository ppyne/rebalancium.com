// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC20Metadata} from "@openzeppelin/contracts/token/ERC20/extensions/IERC20Metadata.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {BaseYieldAdapter} from "./BaseYieldAdapter.sol";

/// @dev The V3 legacy reserve ABI retained by current Origin pools.
struct AaveReserveData {
    uint256 configuration;
    uint128 liquidityIndex;
    uint128 currentLiquidityRate;
    uint128 variableBorrowIndex;
    uint128 currentVariableBorrowRate;
    uint128 currentStableBorrowRate;
    uint40 lastUpdateTimestamp;
    uint16 id;
    address aTokenAddress;
    address stableDebtTokenAddress;
    address variableDebtTokenAddress;
    address interestRateStrategyAddress;
    uint128 accruedToTreasury;
    uint128 unbacked;
    uint128 isolationModeTotalDebt;
}

interface IAaveV3Pool {
    function getReserveData(address asset) external view returns (AaveReserveData memory);
    function getReserveAToken(address asset) external view returns (address);
    function getReserveNormalizedIncome(address asset) external view returns (uint256);
    function getReserveNormalizedVariableDebt(address asset) external view returns (uint256);
    function getVirtualUnderlyingBalance(address asset) external view returns (uint128);
    function getUserConfiguration(address user) external view returns (uint256);
    function supply(address asset, uint256 amount, address onBehalfOf, uint16 referralCode) external;
    function withdraw(address asset, uint256 amount, address to) external returns (uint256);
    function setUserUseReserveAsCollateral(address asset, bool useAsCollateral) external;
}

interface IAaveScaledToken is IERC20 {
    function scaledBalanceOf(address user) external view returns (uint256);
    function scaledTotalSupply() external view returns (uint256);
}

interface IAaveAToken is IAaveScaledToken {
    function UNDERLYING_ASSET_ADDRESS() external view returns (address);
    function POOL() external view returns (address);
    function decimals() external view returns (uint8);
}

/// @notice Research-only supply adapter for a reviewed Aave V3 Origin reserve.
/// @dev No borrowing, debt delegation, leverage, rewards or arbitrary recipient.
///      Requires the virtual-balance and legacy reserve interfaces. Stable debt
///      is unsupported. Pool and aToken are immutable address bindings, not an
///      authentication of an upgradeable proxy's current implementation.
contract AaveV3YieldAdapter is BaseYieldAdapter {
    using SafeERC20 for IERC20;
    uint256 private constant RAY = 1e27;
    uint256 private constant ACTIVE = 1 << 56;
    uint256 private constant FROZEN = 1 << 57;
    uint256 private constant PAUSED = 1 << 60;
    uint256 private constant CAP_MASK = (1 << 36) - 1;
    uint256 private constant BORROW_BITS = type(uint256).max / 3;
    uint256 private constant MAX_ROUNDING = 2; // raw asset units, per action

    IAaveV3Pool public immutable pool;
    IAaveAToken public immutable aToken;
    address public immutable variableDebtToken;

    error InvalidReserve();
    error UnexpectedATokenDelta();
    error DebtOrCollateral();

    event AaveSupplied(uint256 assets, uint256 scaledShares);
    event AaveWithdrawn(uint256 assets, uint256 scaledShares);

    constructor(IERC20 asset_, address manager_, IAaveV3Pool pool_, IAaveAToken aToken_)
        BaseYieldAdapter(asset_, manager_)
    {
        if (address(pool_).code.length == 0 || address(aToken_).code.length == 0 ||
            address(pool_) == address(aToken_) || address(aToken_) == address(asset_) ||
            address(pool_) == manager_ || address(aToken_) == manager_ ||
            aToken_.UNDERLYING_ASSET_ADDRESS() != address(asset_) ||
            aToken_.POOL() != address(pool_) ||
            IERC20Metadata(address(asset_)).decimals() != 6 || aToken_.decimals() != 6)
            revert InvalidReserve();
        pool = pool_;
        aToken = aToken_;
        AaveReserveData memory r = pool_.getReserveData(address(asset_));
        variableDebtToken = r.variableDebtTokenAddress;
        if (r.variableDebtTokenAddress.code.length == 0) revert InvalidReserve();
        _validate(r);
        // Verify modern virtual-balance interface exists (even if reserve is illiquid).
        pool_.getVirtualUnderlyingBalance(address(asset_));
        _requireNoDebt();
    }

    /// @notice Actual scaled supply units, useful for demonstrating accrued interest.
    function positionScaledBalance() public view returns (uint256) {
        return aToken.scaledBalanceOf(address(this));
    }

    function _validate(AaveReserveData memory r) private view {
        if (r.aTokenAddress != address(aToken) || pool.getReserveAToken(asset) != address(aToken) ||
            r.variableDebtTokenAddress != variableDebtToken ||
            r.liquidityIndex < RAY || r.variableBorrowIndex < RAY ||
            r.id >= 128 || ((r.configuration >> 48) & 255) != 6 ||
            r.currentStableBorrowRate != 0 ||
            (r.stableDebtTokenAddress != address(0) && IERC20(r.stableDebtTokenAddress).totalSupply() != 0))
            revert InvalidReserve();
    }

    function _reserve() private view returns (AaveReserveData memory r) {
        r = pool.getReserveData(asset);
        _validate(r);
    }

    function _requireNoDebt() private view {
        if (pool.getUserConfiguration(address(this)) & BORROW_BITS != 0) revert DebtOrCollateral();
    }

    function positionUnits() public view override returns (uint256) { return positionScaledBalance(); }

    function liquidityGroup() public view override returns (bytes32) {
        return bytes32(uint256(uint160(address(pool))));
    }

    function _totalAssets() internal view override returns (uint256) {
        _requireNoDebt();
        _reserve(); // fail closed if the bound reserve identity/quote is unavailable
        return IERC20(asset).balanceOf(address(this)) + aToken.balanceOf(address(this));
    }

    function _depositCapacity() internal view override returns (uint256) {
        _requireNoDebt();
        AaveReserveData memory r = _reserve();
        if (r.configuration & ACTIVE == 0 || r.configuration & (FROZEN | PAUSED) != 0) return 0;
        uint256 virtualCash = pool.getVirtualUnderlyingBalance(asset);
        uint256 capacity = Math.min(type(uint128).max - virtualCash,
            type(uint128).max - positionScaledBalance());
        uint256 cap = ((r.configuration >> 116) & CAP_MASK) * 1e6;
        if (cap == 0) return capacity;

        // Aave checks the supply cap after updating reserve indexes and its
        // accrued treasury balance. Include a conservative upper bound for
        // already accrued treasury shares PLUS all variable debt interest
        // since last update (rather than assuming zero incremental fees).
        uint256 income = pool.getReserveNormalizedIncome(asset);
        uint256 debtIndex = pool.getReserveNormalizedVariableDebt(asset);
        if (income < r.liquidityIndex || debtIndex < r.variableBorrowIndex) revert InvalidReserve();
        uint256 supplied = Math.mulDiv(aToken.scaledTotalSupply() + uint256(r.accruedToTreasury), income, RAY, Math.Rounding.Ceil);
        uint256 pending = Math.mulDiv(IAaveScaledToken(variableDebtToken).scaledTotalSupply(),
            debtIndex - r.variableBorrowIndex, RAY, Math.Rounding.Ceil);
        if (supplied >= cap || pending >= cap - supplied) return 0;
        uint256 room = cap - supplied - pending;
        // Leave two raw units for cap calculation rounding.
        return Math.min(capacity, room > MAX_ROUNDING ? room - MAX_ROUNDING : 0);
    }

    function _liquidAssets() internal view override returns (uint256) {
        _requireNoDebt();
        uint256 cash = IERC20(asset).balanceOf(address(this));
        AaveReserveData memory r = _reserve();
        // Frozen reserves still permit exits; inactive/paused reserves do not.
        if (r.configuration & ACTIVE == 0 || r.configuration & PAUSED != 0) return cash;
        uint256 available = Math.min(IERC20(asset).balanceOf(address(aToken)), pool.getVirtualUnderlyingBalance(asset));
        return cash + Math.min(aToken.balanceOf(address(this)), available);
    }

    function _invest(uint256 assets) internal override {
        IERC20 token = IERC20(asset);
        AaveReserveData memory r = _reserve();
        uint256 beforeCash = token.balanceOf(address(this));
        uint256 beforeScaled = positionScaledBalance();
        uint256 beforeNominal = aToken.balanceOf(address(this));
        token.forceApprove(address(pool), assets);
        pool.supply(asset, assets, address(this), 0);
        token.forceApprove(address(pool), 0);
        // Aave may enable collateral on first supply. Explicitly disable it.
        uint256 collateralBit = uint256(1) << (uint256(r.id) * 2 + 1);
        if (pool.getUserConfiguration(address(this)) & collateralBit != 0)
            pool.setUserUseReserveAsCollateral(asset, false);
        if (pool.getUserConfiguration(address(this)) & (collateralBit | BORROW_BITS) != 0)
            revert DebtOrCollateral();
        uint256 afterCash = token.balanceOf(address(this));
        uint256 afterScaled = positionScaledBalance();
        uint256 afterNominal = aToken.balanceOf(address(this));
        if (afterCash > beforeCash || beforeCash - afterCash != assets ||
            token.allowance(address(this), address(pool)) != 0) revert UnexpectedAssetDelta();
        if (afterScaled <= beforeScaled || afterNominal < beforeNominal ||
            _distance(afterNominal - beforeNominal, assets) > MAX_ROUNDING) revert UnexpectedATokenDelta();
        emit AaveSupplied(assets, afterScaled - beforeScaled);
    }

    function _divest(uint256 assets) internal override {
        IERC20 token = IERC20(asset);
        uint256 beforeCash = token.balanceOf(address(this));
        if (beforeCash >= assets) return;
        uint256 shortfall = assets - beforeCash;
        uint256 beforeScaled = positionScaledBalance();
        uint256 beforeNominal = aToken.balanceOf(address(this));
        uint256 reported = pool.withdraw(asset, shortfall, address(this));
        uint256 afterCash = token.balanceOf(address(this));
        uint256 afterScaled = positionScaledBalance();
        uint256 afterNominal = aToken.balanceOf(address(this));
        _requireNoDebt();
        if (reported != shortfall || afterCash < beforeCash || afterCash - beforeCash != shortfall)
            revert UnexpectedAssetDelta();
        if (afterScaled >= beforeScaled || afterNominal > beforeNominal ||
            _distance(beforeNominal - afterNominal, shortfall) > MAX_ROUNDING) revert UnexpectedATokenDelta();
        emit AaveWithdrawn(shortfall, beforeScaled - afterScaled);
    }

    function _distance(uint256 a, uint256 b) private pure returns (uint256) {
        return a > b ? a - b : b - a;
    }
}
