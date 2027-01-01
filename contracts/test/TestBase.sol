// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

// Minimal Forge cheatcode interface: no forge-std or npm dependencies.
interface Vm {
    function prank(address sender) external;
    function expectRevert() external;
    function expectRevert(bytes4 selector) external;
    function expectEmit(bool topic1, bool topic2, bool topic3, bool data, address emitter) external;
}

abstract contract TestBase {
    Vm internal constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    function eq(uint256 left, uint256 right) internal pure { require(left == right, "uint mismatch"); }
    function eq(address left, address right) internal pure { require(left == right, "address mismatch"); }
    function eq(string memory left, string memory right) internal pure {
        require(keccak256(bytes(left)) == keccak256(bytes(right)), "string mismatch");
    }
}
