// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {ERC20, IERC20, IERC20Metadata} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {ERC4626} from "@openzeppelin/contracts/token/ERC20/extensions/ERC4626.sol";

/// @notice Experimental, asset-backed rUSDC accounting vault, distinct from RUSDC.
/// @dev Phase one accounting only: all assets remain idle in this contract.
///      No lending adapters, privileged mint, asset rescue, fees or deployment logic.
///      Requires a trusted, standard six-decimal asset (intended: native USDC).
///      Fee-on-transfer, rebasing and callback-enabled assets are unsupported.
contract RUSDCVault is ERC4626 {
    error InvalidAsset();
    error ZeroShares();

    constructor(IERC20 asset_)
        ERC20("Rebalancium Treasury USDC", "rUSDC")
        ERC4626(asset_)
    {
        if (address(asset_).code.length == 0 || IERC20Metadata(address(asset_)).decimals() != 6) {
            revert InvalidAsset();
        }
    }

    /// @dev 18-decimal shares backed by a six-decimal asset. At inception,
    ///      one whole USDC buys one whole share. OpenZeppelin's virtual
    ///      assets/shares reduce donation attack profitability and rounding loss.
    function _decimalsOffset() internal pure override returns (uint8) {
        return 12;
    }

    /// @dev Reject a positive deposit that would otherwise mint zero shares.
    function _deposit(address caller, address receiver, uint256 assets, uint256 shares) internal virtual override {
        if (assets != 0 && shares == 0) revert ZeroShares();
        super._deposit(caller, receiver, assets, shares);
    }
}
