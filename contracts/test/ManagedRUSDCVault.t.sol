// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {ManagedRUSDCVault} from "../ManagedRUSDCVault.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {MockYieldAdapter} from "../mocks/MockYieldAdapter.sol";
import {TestBase} from "./TestBase.sol";

contract ManagedRUSDCVaultTest is TestBase {
    uint256 constant U = 1e6;
    uint256 constant S = 1e18;
    uint256 constant MAX = type(uint256).max;
    address constant ALICE = address(0xA11CE);
    address constant BOB = address(0xB0B);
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
        a = new MockYieldAdapter(token, address(manager));
        b = new MockYieldAdapter(token, address(manager));
        c = new MockYieldAdapter(token, address(manager));
        vault.bindTreasury(manager);
    }

    function config(uint16 wa, uint16 wb, uint16 wc, uint16 idle) private {
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](3);
        p[0] = TreasuryManager.Allocation(a, wa, MAX);
        p[1] = TreasuryManager.Allocation(b, wb, MAX);
        p[2] = TreasuryManager.Allocation(c, wc, MAX);
        vault.configureTreasury(p, idle);
    }

    function deposit(address who, uint256 amount) private returns (uint256 result) {
        token.mint(who, amount);
        vm.prank(who); token.approve(address(vault), amount);
        vm.prank(who); result = vault.deposit(amount, who);
    }

    function invest(uint256 amount, uint256 fund) private {
        deposit(ALICE, amount);
        config(4000, 3000, 2000, 1000);
        vault.fundTreasury(fund);
        vault.rebalanceTreasury();
    }

    function backing(uint256 expected) private view {
        eq(vault.totalAssets(), expected);
        eq(token.balanceOf(address(vault)) + manager.totalAssets(), expected);
        eq(token.balanceOf(address(vault)) + token.balanceOf(address(manager))
            + token.balanceOf(address(a)) + token.balanceOf(address(b)) + token.balanceOf(address(c)), expected);
        eq(token.allowance(address(vault), address(manager)), 0);
        eq(token.allowance(address(manager), address(a)), 0);
        eq(token.allowance(address(manager), address(b)), 0);
        eq(token.allowance(address(manager), address(c)), 0);
    }

    function testBindingAndPermissions() public {
        ManagedRUSDCVault fresh = new ManagedRUSDCVault(token, address(this));
        TreasuryManager freshManager = new TreasuryManager(token, address(fresh));
        eq(fresh.maxDeposit(ALICE), 0);
        eq(fresh.maxMint(ALICE), 0);
        vm.expectRevert(); fresh.deposit(U, ALICE);
        vm.expectRevert(ManagedRUSDCVault.InvalidTreasury.selector); fresh.bindTreasury(manager);
        vm.prank(ALICE); vm.expectRevert(ManagedRUSDCVault.UnauthorizedOperator.selector); fresh.bindTreasury(freshManager);
        token.mint(address(freshManager), U);
        vm.expectRevert(ManagedRUSDCVault.InvalidTreasury.selector); fresh.bindTreasury(freshManager);
        token.burn(address(freshManager), U);
        fresh.bindTreasury(freshManager);
        vm.expectRevert(ManagedRUSDCVault.TreasuryAlreadyBound.selector); fresh.bindTreasury(freshManager);
        vm.prank(ALICE); vm.expectRevert(ManagedRUSDCVault.UnauthorizedOperator.selector); vault.fundTreasury(U);
        vm.prank(ALICE); vm.expectRevert(ManagedRUSDCVault.UnauthorizedOperator.selector); vault.setPaused(true);
        vm.expectRevert(TreasuryManager.Unauthorized.selector); manager.rebalance();
    }

    function testNAVIncludesAllPositionsAndLaterDepositAtNAV() public {
        invest(1000 * U, 1000 * U);
        eq(vault.balanceOf(ALICE), 1000 * S);
        eq(token.balanceOf(address(a)), 400 * U);
        eq(token.balanceOf(address(b)), 300 * U);
        eq(token.balanceOf(address(c)), 200 * U);
        backing(1000 * U);
        token.mint(address(a), 80 * U);
        token.burn(address(b), 30 * U);
        backing(1050 * U);
        eq(vault.convertToAssets(1000 * S), 1050 * U - 1);
        uint256 quote = vault.previewDeposit(105 * U);
        eq(deposit(BOB, 105 * U), quote);
        require(quote < 105 * S, "higher NAV");
        backing(1155 * U);
        eq(vault.balanceOf(ALICE), 1000 * S);
        token.mint(address(vault), U);
        backing(1156 * U);
    }

    function testWithdrawUsesVaultThenManagerThenAdapters() public {
        invest(1000 * U, 900 * U);
        vm.prank(ALICE); eq(vault.withdraw(300 * U, ALICE, ALICE), 300 * S);
        eq(token.balanceOf(address(vault)), 0);
        eq(token.balanceOf(address(manager)), 0);
        eq(token.balanceOf(address(a)), 250 * U);
        eq(vault.balanceOf(ALICE), 700 * S);
        backing(700 * U);
        vm.prank(ALICE); eq(vault.redeem(700 * S, ALICE, ALICE), 700 * U);
        backing(0); eq(vault.totalSupply(), 0); eq(token.balanceOf(ALICE), 1000 * U);
    }

    function testLockedAssetsStillCountButLimitExits() public {
        invest(1000 * U, 1000 * U);
        a.setLockedAssets(400 * U); b.setLockedAssets(250 * U); c.setLockedAssets(200 * U);
        eq(vault.availableLiquidity(), 150 * U);
        eq(vault.maxWithdraw(ALICE), 150 * U);
        eq(vault.maxRedeem(ALICE), 150 * S);
        eq(vault.previewRedeem(1000 * S), 1000 * U);
        vm.prank(ALICE); vm.expectRevert(); vault.withdraw(150 * U + 1, ALICE, ALICE);
        vm.prank(ALICE); eq(vault.redeem(150 * S, ALICE, ALICE), 150 * U);
        backing(850 * U);
        eq(vault.maxWithdraw(ALICE), 0);
        a.setLockedAssets(0); b.setLockedAssets(0); c.setLockedAssets(0);
        vm.prank(ALICE); eq(vault.redeem(850 * S, ALICE, ALICE), 850 * U);
        backing(0);
    }

    function testQuoteFailurePauseAndEmergencyRecovery() public {
        invest(1000 * U, 1000 * U);
        a.setQuoteFailure(true);
        eq(vault.maxDeposit(BOB), 0); eq(vault.maxMint(BOB), 0);
        eq(vault.maxWithdraw(ALICE), 0); eq(vault.maxRedeem(ALICE), 0);
        vm.expectRevert(); vault.totalAssets();
        vm.expectRevert(); vault.previewRedeem(S);
        vault.setPaused(true);
        vault.recoverTreasuryIdle(100 * U);
        eq(token.balanceOf(address(vault)), 100 * U);
        a.setQuoteFailure(false);
        backing(1000 * U);
        eq(vault.maxDeposit(BOB), 0);
        vm.expectRevert(ManagedRUSDCVault.VaultPaused.selector); vault.fundTreasury(U);
        vm.expectRevert(ManagedRUSDCVault.VaultPaused.selector); vault.rebalanceTreasury();
        vault.recallTreasuryLiquidity(50 * U);
        backing(1000 * U);
        vm.prank(ALICE); vault.withdraw(200 * U, ALICE, ALICE);
        backing(800 * U);
        vault.setPaused(false);
        require(vault.maxDeposit(BOB) != 0, "still paused");
    }

    function testRollbackOnLaterAdapterFailureRollsBackEntireWithdrawal() public {
        deposit(ALICE, 1000 * U);
        config(5000, 5000, 0, 0);
        vault.fundTreasury(1000 * U); vault.rebalanceTreasury();
        b.setFailures(false, true);
        vm.prank(ALICE); vm.expectRevert(); vault.withdraw(550 * U, ALICE, ALICE);
        backing(1000 * U);
        eq(token.balanceOf(address(a)), 500 * U);
        eq(token.balanceOf(address(b)), 500 * U);
        eq(vault.balanceOf(ALICE), 1000 * S);
        b.setFailures(false, false);
        vm.prank(BOB); vm.expectRevert(); vault.withdraw(550 * U, BOB, ALICE);
        backing(1000 * U);
        vm.prank(ALICE); vault.approve(BOB, 550 * S);
        vm.prank(BOB); vault.withdraw(550 * U, BOB, ALICE);
        backing(450 * U); eq(vault.allowance(ALICE, BOB), 0); eq(token.balanceOf(BOB), 550 * U);
    }

    function testLossBlocksNewIssuanceUntilWorthlessSharesBurned() public {
        deposit(ALICE, 10 * U);
        config(10000, 0, 0, 0);
        vault.fundTreasury(10 * U); vault.rebalanceTreasury();
        token.burn(address(a), 10 * U);
        backing(0); eq(vault.maxDeposit(BOB), 0); eq(vault.maxMint(BOB), 0);
        eq(vault.maxRedeem(ALICE), 10 * S);
        vm.prank(ALICE); eq(vault.redeem(10 * S, ALICE, ALICE), 0);
        eq(vault.totalSupply(), 0);
        eq(deposit(BOB, U), S);
        backing(U);
    }

    function testMintAndRedeemAtNAV() public {
        invest(100 * U, 80 * U);
        token.mint(address(c), 20 * U);
        uint256 shares = 10 * S;
        uint256 assets = vault.previewMint(shares);
        token.mint(BOB, assets);
        vm.prank(BOB); token.approve(address(vault), assets);
        vm.prank(BOB); eq(vault.mint(shares, BOB), assets);
        backing(120 * U + assets);
        uint256 returned = vault.previewRedeem(shares);
        vm.prank(BOB); eq(vault.redeem(shares, BOB, BOB), returned);
        backing(120 * U + assets - returned);
    }

    function testFuzzCombinedNAVAndWithdrawal(uint256 x, uint256 y, uint256 z) public {
        uint256 amount = (x % 1000000 + 1) * U;
        invest(amount, amount / 2);
        uint256 gain = y % (amount + 1);
        token.mint(address(a), gain);
        uint256 locked = z % (token.balanceOf(address(a)) + 1);
        a.setLockedAssets(locked);
        uint256 beforeNAV = amount + gain;
        backing(beforeNAV);
        uint256 take = z % (vault.maxWithdraw(ALICE) + 1);
        uint256 shares = vault.previewWithdraw(take);
        vm.prank(ALICE); eq(vault.withdraw(take, ALICE, ALICE), shares);
        backing(beforeNAV - take); eq(token.balanceOf(ALICE), take);
    }

    function testFuzzSecondDepositorNAV(uint256 x, uint256 y, uint256 z) public {
        uint256 amount = (x % 100000 + 1) * U;
        invest(amount, amount);
        uint256 gain = y % (amount + 1);
        token.mint(address(b), gain);
        uint256 next = (z % 100000 + 1) * U;
        uint256 quote = vault.previewDeposit(next);
        eq(deposit(BOB, next), quote);
        backing(amount + gain + next);
        uint256 cash = vault.previewRedeem(quote);
        require(cash <= next, "round trip profit");
        vm.prank(BOB); eq(vault.redeem(quote, BOB, BOB), cash);
        backing(amount + gain + next - cash);
    }
}
