// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {ManagedRUSDCVault} from "../ManagedRUSDCVault.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {MockYieldAdapter} from "../mocks/MockYieldAdapter.sol";
import {TestBase} from "./TestBase.sol";

contract TreasuryConsolidationTest is TestBase {
    uint256 constant U = 1e6;
    address constant ALICE = address(0xA11CE);
    MockUSDC token;
    ManagedRUSDCVault vault;
    TreasuryManager manager;
    MockYieldAdapter a;
    MockYieldAdapter b;
    MockYieldAdapter c;
    function setUp() public {
        token = new MockUSDC(6);
        vault = new ManagedRUSDCVault(token, address(this));
        manager = new TreasuryManager(token, address(vault));
        vault.bindTreasury(manager);
        a = new MockYieldAdapter(token, address(manager));
        b = new MockYieldAdapter(token, address(manager));
        c = new MockYieldAdapter(token, address(manager));
        token.mint(ALICE, 1000 * U);
        vm.prank(ALICE); token.approve(address(vault), 1000 * U);
        vm.prank(ALICE); vault.deposit(1000 * U, ALICE);
        vault.fundTreasury(1000 * U);
    }
    function config(uint16 wa, uint16 wb, uint16 wc, uint16 idle) private {
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](3);
        p[0] = TreasuryManager.Allocation(a, wa, type(uint256).max);
        p[1] = TreasuryManager.Allocation(b, wb, type(uint256).max);
        p[2] = TreasuryManager.Allocation(c, wc, type(uint256).max);
        vault.configureTreasury(p, idle);
    }
    function testKnownMinimumSkipsInfeasibleDeficit() public {
        config(4000, 3000, 2000, 1000);
        a.setMinimumDeposit(401 * U);
        (uint256 withdrawn, uint256 deposited, bool met) = vault.rebalanceTreasury();
        eq(withdrawn, 0); eq(deposited, 500 * U); require(!met, "targets met");
        eq(a.totalAssets(), 0); eq(b.totalAssets(), 300 * U); eq(c.totalAssets(), 200 * U);
        eq(token.balanceOf(address(manager)), 500 * U);
        vm.expectRevert(TreasuryManager.InvalidAdjustment.selector);
        vault.adjustTreasuryPosition(0, 400 * U, true, 2);
        a.setMinimumDeposit(400 * U);
        vault.rebalanceTreasury(); eq(a.totalAssets(), 400 * U);
        eq(vault.totalAssets(), 1000 * U);
    }
    function testProRataBelowMinimumRemainsIdle() public {
        config(10000, 0, 0, 0);
        vault.rebalanceTreasury();
        a.setLockedAssets(800 * U);
        config(0, 4500, 4500, 1000);
        b.setMinimumDeposit(60 * U);
        (uint256 withdrawn, uint256 deposited, bool met) = vault.rebalanceTreasury();
        eq(withdrawn, 200 * U); eq(deposited, 50 * U); require(!met, "targets met");
        eq(a.totalAssets(), 800 * U); eq(b.totalAssets(), 0); eq(c.totalAssets(), 50 * U);
        eq(token.balanceOf(address(manager)), 150 * U);
        eq(vault.totalAssets(), 1000 * U);
    }
    function testSharedLiquidityLargestQuoteAndAlignedRecall() public {
        bytes32 shared = keccak256("shared reserve");
        a.setLiquidityGroup(shared); b.setLiquidityGroup(shared);
        config(4000, 3000, 2000, 1000);
        vault.rebalanceTreasury();
        a.setLockedAssets(350 * U); b.setLockedAssets(100 * U);
        eq(vault.totalAssets(), 1000 * U);
        // 100 idle + max(50,200) shared + 200 independent.
        eq(vault.availableLiquidity(), 500 * U);
        eq(vault.maxWithdraw(ALICE), 500 * U);
        vm.prank(ALICE); vm.expectRevert(); vault.withdraw(500 * U + 1, ALICE, ALICE);
        vm.prank(ALICE); vault.withdraw(250 * U, ALICE, ALICE);
        eq(a.totalAssets(), 400 * U); eq(b.totalAssets(), 150 * U); eq(c.totalAssets(), 200 * U);
        eq(vault.totalAssets(), 750 * U);
        eq(token.balanceOf(ALICE), 250 * U);
    }
    function testSharedLiquidityTieUsesFirstAndNAVCountsAll() public {
        bytes32 shared = keccak256("shared reserve");
        a.setLiquidityGroup(shared); b.setLiquidityGroup(shared); c.setLiquidityGroup(shared);
        config(4000, 3000, 2000, 1000);
        vault.rebalanceTreasury();
        a.setLockedAssets(200 * U); b.setLockedAssets(100 * U);
        eq(vault.availableLiquidity(), 300 * U); eq(vault.totalAssets(), 1000 * U);
        vm.prank(ALICE); vault.withdraw(300 * U, ALICE, ALICE);
        eq(a.totalAssets(), 200 * U); eq(b.totalAssets(), 300 * U); eq(c.totalAssets(), 200 * U);
        eq(vault.totalAssets(), 700 * U);
    }
    function testExplicitRecallOfOtherSharedPositionRemainsAvailable() public {
        a.setLiquidityGroup(keccak256("group")); b.setLiquidityGroup(keccak256("group"));
        config(4000, 3000, 2000, 1000);
        vault.rebalanceTreasury();
        // Smaller group member is deliberately excluded from automatic quote.
        vault.adjustTreasuryPosition(1, 100 * U, false, 0);
        vault.recoverTreasuryIdle(100 * U);
        eq(b.totalAssets(), 200 * U);
        eq(vault.totalAssets(), 1000 * U); eq(token.balanceOf(address(vault)), 100 * U);
    }
}
