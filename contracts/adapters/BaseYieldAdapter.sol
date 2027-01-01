// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {IYieldAdapter} from "./IYieldAdapter.sol";

/// @notice Shared access, transfer and reentrancy controls for yield adapters.
/// @dev No owner, configurable receiver, arbitrary calls, delegatecall or rescue.
///      Concrete adapters remain responsible for truthful NAV/liquidity quotes,
///      protocol-specific approvals, execution costs and slippage controls.
///      The future vault must authenticate and review each concrete adapter.
abstract contract BaseYieldAdapter is IYieldAdapter, ReentrancyGuard {
    using SafeERC20 for IERC20;

    address public immutable override asset;
    address public immutable override vault;

    error InvalidAsset();
    error InvalidVault();
    error Unauthorized();
    error ZeroAmount();
    error BelowMinimumDeposit(uint256 requested, uint256 minimum);
    error DepositCapacityExceeded(uint256 requested, uint256 available);
    error InsufficientLiquidity(uint256 requested, uint256 available);
    error UnexpectedAssetDelta();

    /// @dev The vault/controller must already be deployed. This only checks
    ///      contract identity structurally, not the authenticity of its code.
    constructor(IERC20 asset_, address vault_) {
        if (address(asset_).code.length == 0) revert InvalidAsset();
        if (vault_.code.length == 0 || vault_ == address(asset_)) revert InvalidVault();
        asset = address(asset_);
        vault = vault_;
    }

    modifier onlyVault() {
        if (msg.sender != vault) revert Unauthorized();
        _;
    }

    function totalAssets() public view override returns (uint256) {
        return _totalAssets();
    }

    function positionUnits() public view virtual override returns (uint256) { return 0; }

    function hasPosition() public view override returns (bool) {
        return positionUnits() != 0 || IERC20(asset).balanceOf(address(this)) != 0 || totalAssets() != 0;
    }

    function minimumDeposit() public view virtual override returns (uint256) { return 1; }

    function liquidityGroup() public view virtual override returns (bytes32) {
        return bytes32(uint256(uint160(address(this))));
    }

    function maxDeposit() public view override returns (uint256) {
        uint256 cap = _depositCapacity();
        return cap == 0 || cap < minimumDeposit() ? 0 : cap;
    }

    function maxWithdraw() public view override returns (uint256) {
        uint256 liquidity = _liquidAssets();
        uint256 value = totalAssets();
        return liquidity < value ? liquidity : value;
    }

    function deposit(uint256 assets) external override onlyVault nonReentrant {
        if (assets == 0) revert ZeroAmount();
        uint256 minimum = minimumDeposit();
        if (assets < minimum) revert BelowMinimumDeposit(assets, minimum);
        uint256 capacity = maxDeposit();
        if (assets > capacity) revert DepositCapacityExceeded(assets, capacity);

        IERC20 token = IERC20(asset);
        uint256 vaultBefore = token.balanceOf(vault);
        uint256 adapterBefore = token.balanceOf(address(this));
        token.safeTransferFrom(vault, address(this), assets);
        // Reject non-exact transfers (e.g. fee-on-transfer tokens).
        _checkMovement(vaultBefore, token.balanceOf(vault), adapterBefore, token.balanceOf(address(this)), assets);
        _invest(assets);
        if (token.balanceOf(vault) != vaultBefore - assets) revert UnexpectedAssetDelta();
        emit Deposited(vault, assets);
    }

    function withdraw(uint256 assets) external override onlyVault nonReentrant {
        if (assets == 0) revert ZeroAmount();
        uint256 liquidity = maxWithdraw();
        if (assets > liquidity) revert InsufficientLiquidity(assets, liquidity);

        IERC20 token = IERC20(asset);
        uint256 vaultBefore = token.balanceOf(vault);
        _divest(assets);
        // Concrete adapter must make the requested assets available locally,
        // not transfer directly to the vault or a third party.
        uint256 adapterBefore = token.balanceOf(address(this));
        if (adapterBefore < assets) revert InsufficientLiquidity(assets, adapterBefore);
        token.safeTransfer(vault, assets);
        _checkMovement(adapterBefore, token.balanceOf(address(this)), vaultBefore, token.balanceOf(vault), assets);
        emit Withdrawn(vault, assets);
    }

    function _checkMovement(
        uint256 fromBefore, uint256 fromAfter, uint256 toBefore, uint256 toAfter, uint256 assets
    ) private pure {
        if (fromAfter > fromBefore || toAfter < toBefore ||
            fromBefore - fromAfter != assets || toAfter - toBefore != assets) {
            revert UnexpectedAssetDelta();
        }
    }

    function _totalAssets() internal view virtual returns (uint256);
    function _depositCapacity() internal view virtual returns (uint256);
    function _liquidAssets() internal view virtual returns (uint256);
    function _invest(uint256 assets) internal virtual;
    function _divest(uint256 assets) internal virtual;
}
