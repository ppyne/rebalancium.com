// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";

/// @dev LOCAL TESTS ONLY. Unrestricted mint/burn simulate gains and losses.
///      Never deploy as a real asset.
contract MockUSDC is ERC20 {
    uint8 private immutable mockDecimals;

    constructor(uint8 decimals_) ERC20("Mock USDC", "mUSDC") {
        mockDecimals = decimals_;
    }

    function decimals() public view override returns (uint8) { return mockDecimals; }
    function mint(address account, uint256 amount) external { _mint(account, amount); }
    function burn(address account, uint256 amount) external { _burn(account, amount); }
}
