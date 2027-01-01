// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;
import {ManagedRUSDCVault} from "../ManagedRUSDCVault.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {TestBase} from "./TestBase.sol";

contract CheckedVaultTest is TestBase {
    uint256 constant U = 1e6;
    address constant ALICE = address(0xA11CE);
    MockUSDC token;
    ManagedRUSDCVault vault;
    function setUp() public {
        token = new MockUSDC(6);
        vault = new ManagedRUSDCVault(token,address(this));
        vault.bindTreasury(new TreasuryManager(token,address(vault)));
        token.mint(ALICE,100*U);
        vm.prank(ALICE); token.approve(address(vault),100*U);
    }
    function testCheckedRoundTrip() public {
        eq(vault.checkedOperationsVersion(),1);
        uint256 quote = vault.previewDeposit(50*U);
        vm.prank(ALICE); eq(vault.depositChecked(50*U,quote,block.timestamp),quote);
        eq(vault.balanceOf(ALICE),quote);
        uint256 assets = vault.previewRedeem(quote);
        vm.prank(ALICE); eq(vault.redeemChecked(quote,assets,block.timestamp),assets);
        eq(vault.balanceOf(ALICE),0);
        eq(token.balanceOf(ALICE),100*U);
    }
    function testDepositMinimumRevertsAtomically() public {
        uint256 quote = vault.previewDeposit(50*U);
        vm.prank(ALICE); vm.expectRevert(ManagedRUSDCVault.MinimumOutputNotMet.selector);
        vault.depositChecked(50*U,quote+1,block.timestamp);
        eq(vault.totalSupply(),0); eq(token.balanceOf(ALICE),100*U);
        eq(token.allowance(ALICE,address(vault)),100*U);
    }
    function testRedeemMinimumRevertsAtomically() public {
        vm.prank(ALICE); uint256 shares = vault.depositChecked(50*U,1,block.timestamp);
        uint256 quote = vault.previewRedeem(shares);
        vm.prank(ALICE); vm.expectRevert(ManagedRUSDCVault.MinimumOutputNotMet.selector);
        vault.redeemChecked(shares,quote+1,block.timestamp);
        eq(vault.balanceOf(ALICE),shares); eq(vault.totalAssets(),50*U);
        eq(token.balanceOf(ALICE),50*U);
    }
    function testRejectExpiredZeroAndPaused() public {
        vm.prank(ALICE); vm.expectRevert(ManagedRUSDCVault.ExpiredTransaction.selector);
        vault.depositChecked(U,1,block.timestamp-1);
        vm.prank(ALICE); vm.expectRevert(ManagedRUSDCVault.InvalidCheckedAmount.selector);
        vault.depositChecked(U,0,block.timestamp);
        vault.setPaused(true);
        vm.prank(ALICE); vm.expectRevert(); vault.depositChecked(U,1,block.timestamp);
    }
}
