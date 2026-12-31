// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

/// @notice Non-transferable bookkeeping units for an externally held USDC reserve.
/// @dev No underlying assets, redemption, custody, market value or price guarantee.
contract RUSDC {
    string public constant name = "Rebalancium Reserve USDC";
    string public constant symbol = "rUSDC";
    uint8 public constant decimals = 6;
    address public immutable owner;
    uint256 public totalSupply;

    event Transfer(address indexed from, address indexed to, uint256 value);
    error Unauthorized();
    error NonTransferable();
    error InvalidOwner();
    error ZeroAmount();

    constructor(address owner_) {
        if (owner_ == address(0)) revert InvalidOwner();
        owner = owner_;
    }

    modifier onlyOwner() {
        if (msg.sender != owner) revert Unauthorized();
        _;
    }

    function balanceOf(address account) external view returns (uint256) {
        return account == owner ? totalSupply : 0;
    }

    function mint(uint256 amount) external onlyOwner {
        if (amount == 0) revert ZeroAmount();
        totalSupply += amount;
        emit Transfer(address(0), owner, amount);
    }

    function burn(uint256 amount) external onlyOwner {
        if (amount == 0) revert ZeroAmount();
        totalSupply -= amount;
        emit Transfer(owner, address(0), amount);
    }

    function allowance(address, address) external pure returns (uint256) { return 0; }
    function approve(address, uint256) external pure returns (bool) { revert NonTransferable(); }
    function transfer(address, uint256) external pure returns (bool) { revert NonTransferable(); }
    function transferFrom(address, address, uint256) external pure returns (bool) { revert NonTransferable(); }
}
