// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {RUSDCVault} from "../RUSDCVault.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {TestBase} from "./TestBase.sol";

contract RUSDCVaultTest is TestBase {
    uint256 private constant U = 1e6;
    uint256 private constant S = 1e18;
    uint256 private constant OFFSET = 1e12;
    address private constant ALICE = address(0xA11CE);
    address private constant BOB = address(0xB0B);
    address private constant CAROL = address(0xCA401);
    MockUSDC private token;
    RUSDCVault private vault;
    event Deposit(address indexed sender, address indexed owner, uint256 assets, uint256 shares);
    event Withdraw(address indexed sender, address indexed receiver, address indexed owner, uint256 assets, uint256 shares);

    function setUp() public {
        token = new MockUSDC(6);
        vault = new RUSDCVault(token);
        address[3] memory users = [ALICE, BOB, CAROL];
        for (uint256 i = 0; i < users.length; ++i) {
            token.mint(users[i], 1000 * U);
            vm.prank(users[i]);
            token.approve(address(vault), type(uint256).max);
        }
    }

    function deposit(address user, uint256 assets) private returns (uint256) {
        vm.prank(user);
        return vault.deposit(assets, user);
    }
    function redeem(address user, uint256 shares) private returns (uint256) {
        vm.prank(user);
        return vault.redeem(shares, user, user);
    }
    function ceilDiv(uint256 a, uint256 b) private pure returns (uint256) {
        return (a + b - 1) / b;
    }

    function testAssetValidationAndInitialConversion() public {
        vm.expectRevert(RUSDCVault.InvalidAsset.selector);
        new RUSDCVault(IERC20(address(0)));
        vm.expectRevert(RUSDCVault.InvalidAsset.selector);
        new RUSDCVault(IERC20(ALICE));
        MockUSDC invalid = new MockUSDC(18);
        vm.expectRevert(RUSDCVault.InvalidAsset.selector);
        new RUSDCVault(invalid);
        eq(vault.asset(), address(token));
        eq(vault.symbol(), "rUSDC");
        eq(vault.name(), "Rebalancium Treasury USDC");
        eq(vault.decimals(), 18);
        eq(vault.totalAssets(), 0);
        eq(vault.totalSupply(), 0);
        eq(vault.convertToShares(U), S);
        eq(vault.convertToAssets(S), U);
        eq(vault.maxWithdraw(ALICE), 0);
        eq(vault.maxRedeem(ALICE), 0);
        eq(vault.maxDeposit(ALICE), type(uint256).max);
        eq(vault.maxMint(ALICE), type(uint256).max);
    }

    function testFourOperationsPreviewsBalancesAndEvents() public {
        uint256 assets = 100 * U;
        uint256 shares = 100 * S;
        eq(vault.previewDeposit(assets), shares);
        vm.expectEmit(true, true, false, true, address(vault));
        emit Deposit(ALICE, ALICE, assets, shares);
        eq(deposit(ALICE, assets), shares);
        eq(token.balanceOf(ALICE), 900 * U);
        eq(token.balanceOf(address(vault)), assets);
        eq(vault.balanceOf(ALICE), shares);
        uint256 more = 25 * S;
        eq(vault.previewMint(more), 25 * U);
        vm.prank(BOB);
        eq(vault.mint(more, BOB), 25 * U);
        eq(vault.totalSupply(), 125 * S);
        eq(vault.totalAssets(), 125 * U);
        eq(vault.previewWithdraw(40 * U), 40 * S);
        vm.expectEmit(true, true, true, true, address(vault));
        emit Withdraw(ALICE, CAROL, ALICE, 40 * U, 40 * S);
        vm.prank(ALICE);
        eq(vault.withdraw(40 * U, CAROL, ALICE), 40 * S);
        eq(vault.balanceOf(ALICE), 60 * S);
        eq(token.balanceOf(CAROL), 1040 * U);
        eq(vault.maxWithdraw(ALICE), 60 * U);
        eq(vault.maxRedeem(ALICE), 60 * S);
        eq(vault.previewRedeem(60 * S), 60 * U);
        eq(redeem(ALICE, 60 * S), 60 * U);
        eq(redeem(BOB, more), 25 * U);
        eq(vault.totalSupply(), 0);
        eq(vault.totalAssets(), 0);
        eq(token.balanceOf(ALICE), 960 * U);
    }

    function testShareTransferAndDelegatedAllowance() public {
        vm.prank(ALICE);
        token.approve(address(vault), 0);
        vm.prank(ALICE);
        vm.expectRevert();
        vault.deposit(U, ALICE);
        vm.prank(ALICE);
        vm.expectRevert();
        vault.mint(S, ALICE);
        vm.prank(ALICE);
        token.approve(address(vault), 100 * U);
        deposit(ALICE, 100 * U);
        vm.prank(ALICE);
        require(vault.transfer(BOB, 10 * S), "transfer failed");
        vm.prank(CAROL);
        vm.expectRevert();
        vault.withdraw(U, CAROL, ALICE);
        vm.prank(CAROL);
        vm.expectRevert();
        vault.redeem(S, CAROL, ALICE);
        vm.prank(ALICE);
        vm.expectRevert();
        vault.withdraw(91 * U, ALICE, ALICE);
        vm.prank(ALICE);
        vm.expectRevert();
        vault.redeem(91 * S, ALICE, ALICE);
        vm.prank(BOB);
        vm.expectRevert();
        vault.deposit(U, address(0));
        vm.prank(ALICE);
        vm.expectRevert();
        vault.withdraw(U, address(0), ALICE);
        vm.prank(ALICE);
        vault.approve(CAROL, 5 * S);
        vm.prank(CAROL);
        eq(vault.withdraw(5 * U, CAROL, ALICE), 5 * S);
        eq(vault.allowance(ALICE, CAROL), 0);
        eq(vault.balanceOf(ALICE), 85 * S);
        eq(vault.balanceOf(BOB), 10 * S);
        eq(token.balanceOf(CAROL), 1005 * U);
        vm.prank(CAROL);
        vm.expectRevert();
        vault.redeem(S, CAROL, ALICE);
        eq(redeem(BOB, 10 * S), 10 * U);
        eq(token.balanceOf(BOB), 1010 * U);
    }

    function testSimulatedGainAndLaterDepositAtNAV() public {
        deposit(ALICE, 100 * U);
        deposit(BOB, 200 * U);
        token.mint(address(vault), 30 * U);
        eq(vault.totalAssets(), 330 * U);
        eq(vault.totalSupply(), 300 * S);
        eq(vault.balanceOf(ALICE), 100 * S);
        eq(vault.balanceOf(BOB), 200 * S);
        eq(vault.convertToAssets(100 * S), 110 * U - 1);
        eq(vault.convertToAssets(200 * S), 220 * U - 1);
        uint256 expected = 110 * U * (300 * S + OFFSET) / (330 * U + 1);
        eq(vault.previewDeposit(110 * U), expected);
        eq(deposit(CAROL, 110 * U), expected);
        eq(vault.balanceOf(CAROL), expected);
        uint256 out = vault.previewRedeem(100 * S);
        eq(redeem(ALICE, 100 * S), out);
        eq(token.balanceOf(ALICE), 900 * U + out);
        eq(vault.totalAssets(), 440 * U - out);
    }

    function testRoundingDirections() public {
        deposit(ALICE, 7 * U);
        token.mint(address(vault), 3 * U + 1);
        uint256 supply = vault.totalSupply() + OFFSET;
        uint256 assets = vault.totalAssets() + 1;
        uint256[4] memory assetAmounts = [uint256(1), 123456, U, 2 * U + 7];
        uint256[4] memory shareAmounts = [uint256(1), OFFSET, S + 3, 2 * S];
        for (uint256 i = 0; i < 4; ++i) {
            eq(vault.previewDeposit(assetAmounts[i]), assetAmounts[i] * supply / assets);
            eq(vault.previewWithdraw(assetAmounts[i]), ceilDiv(assetAmounts[i] * supply, assets));
            eq(vault.previewRedeem(shareAmounts[i]), shareAmounts[i] * assets / supply);
            eq(vault.previewMint(shareAmounts[i]), ceilDiv(shareAmounts[i] * assets, supply));
        }
        eq(vault.previewRedeem(1), 0);
        eq(vault.previewMint(1), 1);
    }

    function testPartialAndCompleteLoss() public {
        deposit(ALICE, 100 * U);
        deposit(BOB, 100 * U);
        token.burn(address(vault), 50 * U);
        eq(vault.totalAssets(), 150 * U);
        eq(vault.maxWithdraw(ALICE), 75 * U);
        eq(vault.balanceOf(ALICE), 100 * S);
        vm.prank(ALICE);
        vm.expectRevert();
        vault.withdraw(100 * U, ALICE, ALICE);
        vm.prank(ALICE);
        vault.withdraw(75 * U, ALICE, ALICE);
        eq(vault.totalAssets(), 75 * U);
        token.burn(address(vault), 75 * U);
        eq(vault.totalAssets(), 0);
        vm.prank(BOB);
        vm.expectRevert();
        vault.withdraw(U, BOB, BOB);
        eq(token.balanceOf(address(vault)), 0);
        eq(vault.maxWithdraw(BOB), 0);
        eq(vault.previewRedeem(vault.balanceOf(BOB)), 0);
        eq(redeem(BOB, vault.balanceOf(BOB)), 0);
        eq(vault.balanceOf(BOB), 0);
    }

    function testFirstDepositorDonationAttack() public {
        deposit(ALICE, 1);
        vm.prank(ALICE);
        token.transfer(address(vault), 100 * U);
        uint256 victim = 100 * U;
        uint256 expected = vault.previewDeposit(victim);
        require(expected > 0, "victim zero shares");
        eq(deposit(BOB, victim), expected);
        eq(vault.balanceOf(BOB), expected);
        uint256 attackerOut = vault.previewRedeem(vault.balanceOf(ALICE));
        require(attackerOut < 100 * U + 1, "attacker recovered donation");
        eq(redeem(ALICE, vault.balanceOf(ALICE)), attackerOut);
        uint256 victimOut = vault.previewRedeem(vault.balanceOf(BOB));
        require(victimOut >= victim - 1, "victim loses more than rounding");
        eq(redeem(BOB, vault.balanceOf(BOB)), victimOut);
        require(token.balanceOf(BOB) >= 1000 * U - 1, "victim balance loss");
    }

    function testExtremeDonationRejectsZeroShares() public {
        token.mint(address(vault), OFFSET * 10);
        eq(vault.previewDeposit(1), 0);
        uint256 prior = token.balanceOf(ALICE);
        vm.prank(ALICE);
        vm.expectRevert(RUSDCVault.ZeroShares.selector);
        vault.deposit(1, ALICE);
        eq(token.balanceOf(ALICE), prior);
        eq(vault.totalSupply(), 0);
    }

    // Fuzz bounded input values to avoid unrelated overflows or insufficient mock balances.
    function testFuzzDepositRedeemConservesAssets(uint256 rawAssets, uint256 rawGain) public {
        uint256 assets = rawAssets % (1000 * U) + 1;
        uint256 gain = rawGain % (1000 * U);
        uint256 shares = deposit(ALICE, assets);
        eq(shares, assets * OFFSET);
        token.mint(address(vault), gain);
        uint256 beforeAssets = vault.totalAssets();
        uint256 out = vault.previewRedeem(shares);
        require(out <= beforeAssets, "cannot redeem more than backing");
        eq(redeem(ALICE, shares), out);
        eq(vault.totalSupply(), 0);
        eq(vault.totalAssets() + out, beforeAssets);
        eq(token.balanceOf(ALICE), 1000 * U - assets + out);
    }

    function testFuzzTwoDepositorsConserveAssets(uint256 x, uint256 y, uint256 z) public {
        uint256 a = x % (1000 * U) + 1;
        uint256 b = y % (1000 * U) + 1;
        uint256 loss = z % (a + b + 1);
        uint256 sa = deposit(ALICE, a);
        uint256 sb = deposit(BOB, b);
        token.burn(address(vault), loss);
        uint256 backing = a + b - loss;
        eq(vault.totalAssets(), backing);
        uint256 oa = redeem(ALICE, sa);
        uint256 ob = redeem(BOB, sb);
        eq(vault.totalSupply(), 0);
        eq(vault.totalAssets() + oa + ob, backing);
        require(oa + ob <= backing, "withdrawals exceed backing");
    }
}
