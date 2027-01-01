// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {RUSDC} from "../RUSDC.sol";
import {TestBase} from "./TestBase.sol";

contract RUSDCTest is TestBase {
    address private constant OWNER = address(0xA11CE);
    address private constant OTHER = address(0xB0B);
    RUSDC private token;
    event Transfer(address indexed from, address indexed to, uint256 value);

    function setUp() public { token = new RUSDC(OWNER); }

    function testMetadataAndInvalidOwner() public {
        vm.expectRevert(RUSDC.InvalidOwner.selector);
        new RUSDC(address(0));
        eq(token.owner(), OWNER);
        eq(token.symbol(), "rUSDC");
        eq(token.decimals(), 6);
        eq(token.balanceOf(OWNER), 0);
        eq(token.totalSupply(), 0);
    }

    function testMintBurnPermissionsAndEvents() public {
        vm.prank(OTHER);
        vm.expectRevert(RUSDC.Unauthorized.selector);
        token.mint(1);
        vm.prank(OTHER);
        vm.expectRevert(RUSDC.Unauthorized.selector);
        token.burn(1);
        vm.prank(OWNER);
        vm.expectRevert(RUSDC.ZeroAmount.selector);
        token.mint(0);
        vm.expectEmit(true, true, false, true, address(token));
        emit Transfer(address(0), OWNER, 200_000_000);
        vm.prank(OWNER);
        token.mint(200_000_000);
        eq(token.totalSupply(), 200_000_000);
        eq(token.balanceOf(OWNER), 200_000_000);
        eq(token.balanceOf(OTHER), 0);
        vm.prank(OWNER);
        vm.expectRevert();
        token.burn(200_000_001);
        vm.prank(OWNER);
        vm.expectRevert(RUSDC.ZeroAmount.selector);
        token.burn(0);
        vm.expectEmit(true, true, false, true, address(token));
        emit Transfer(OWNER, address(0), 80_000_000);
        vm.prank(OWNER);
        token.burn(80_000_000);
        eq(token.totalSupply(), 120_000_000);
        eq(token.balanceOf(OWNER), 120_000_000);
    }

    function testNonTransferability() public {
        vm.prank(OWNER);
        vm.expectRevert(RUSDC.NonTransferable.selector);
        token.transfer(OTHER, 1);
        vm.prank(OWNER);
        vm.expectRevert(RUSDC.NonTransferable.selector);
        token.approve(OTHER, 1);
        vm.prank(OTHER);
        vm.expectRevert(RUSDC.NonTransferable.selector);
        token.transferFrom(OWNER, OTHER, 1);
        eq(token.allowance(OWNER, OTHER), 0);
    }
}
