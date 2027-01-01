// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {ERC4626} from "@openzeppelin/contracts/token/ERC20/extensions/ERC4626.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {SparkYieldAdapter, ISparkUSDCVault} from "../adapters/SparkYieldAdapter.sol";
import {BaseYieldAdapter} from "../adapters/BaseYieldAdapter.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {TestBase} from "./TestBase.sol";

/// @dev ERC-4626 double for the synchronous Spark interface, not a PSM simulator.
contract MockSparkVault is ERC4626 {
    uint256 public capacity = type(uint256).max;
    uint256 public liquidity = type(uint256).max;
    bool public badReturn;
    bool public failQuote;
    bool public failExecution;
    constructor(IERC20 token) ERC20("Mock Spark USDC Vault", "sUSDC") ERC4626(token) {}
    function _decimalsOffset() internal pure override returns (uint8) { return 12; }
    function limits(uint256 c, uint256 l) external { capacity = c; liquidity = l; }
    function faults(bool bad, bool quote, bool execution) external {
        badReturn = bad; failQuote = quote; failExecution = execution;
    }
    function totalAssets() public view override returns (uint256) {
        require(!failQuote, "rate unavailable");
        return super.totalAssets();
    }
    function maxDeposit(address) public view override returns (uint256) { return capacity; }
    function maxWithdraw(address who) public view override returns (uint256) {
        return Math.min(liquidity, super.maxWithdraw(who));
    }
    function deposit(uint256 assets, address receiver, uint256 minShares, uint16 referral) external returns (uint256) {
        require(!failExecution && referral == 0 && minShares == previewDeposit(assets), "invalid execution");
        uint256 shares = super.deposit(assets, receiver);
        return badReturn ? shares + 1 : shares;
    }
    function withdraw(uint256 assets, address receiver, address owner, uint256 maxShares) external returns (uint256) {
        require(!failExecution && maxShares == previewWithdraw(assets), "invalid execution");
        uint256 shares = super.withdraw(assets, receiver, owner);
        return badReturn ? shares + 1 : shares;
    }
}

contract SparkYieldAdapterTest is TestBase {
    uint256 constant U = 1e6;
    MockUSDC token;
    MockSparkVault externalVault;
    SparkYieldAdapter adapter;

    function setUp() public {
        token = new MockUSDC(6);
        externalVault = new MockSparkVault(token);
        adapter = new SparkYieldAdapter(token, address(this), ISparkUSDCVault(address(externalVault)));
        token.mint(address(this), 10000 * U);
        token.approve(address(adapter), type(uint256).max);
    }
    function testIdentityAndExactExecution() public {
        eq(adapter.asset(), address(token)); eq(adapter.vault(), address(this));
        eq(address(adapter.spark()), address(externalVault));
        eq(adapter.totalAssets(), 0);
        adapter.deposit(100 * U);
        eq(adapter.positionShares(), 100e18); eq(adapter.totalAssets(), 100 * U);
        eq(token.allowance(address(adapter), address(externalVault)), 0);
        adapter.withdraw(40 * U);
        eq(adapter.positionShares(), 60e18); eq(adapter.totalAssets(), 60 * U);
        adapter.withdraw(60 * U);
        eq(adapter.totalAssets(), 0); eq(adapter.positionShares(), 0);
    }
    function testRejectInvalidVaultAndAsset() public {
        vm.expectRevert(SparkYieldAdapter.InvalidSpark.selector);
        new SparkYieldAdapter(token, address(this), ISparkUSDCVault(address(0)));
        MockSparkVault other = new MockSparkVault(new MockUSDC(6));
        vm.expectRevert(SparkYieldAdapter.InvalidSpark.selector);
        new SparkYieldAdapter(token, address(this), ISparkUSDCVault(address(other)));
    }
    function testGainLossAndIndependentLiquidity() public {
        adapter.deposit(100 * U);
        uint256 shares = adapter.positionShares();
        token.mint(address(externalVault), 10 * U);
        uint256 nav = externalVault.convertToAssets(shares);
        require(nav > 100 * U, "gain missing"); eq(adapter.totalAssets(), nav);
        externalVault.limits(3 * U, 20 * U);
        eq(adapter.maxDeposit(), 3 * U); eq(adapter.maxWithdraw(), 20 * U);
        vm.expectRevert(); adapter.deposit(3 * U + 1);
        vm.expectRevert(); adapter.withdraw(20 * U + 1);
        token.mint(address(adapter), 5 * U);
        eq(adapter.maxWithdraw(), 25 * U); eq(adapter.totalAssets(), nav + 5 * U);
        adapter.withdraw(4 * U); eq(adapter.positionShares(), shares);
        token.burn(address(externalVault), 20 * U);
        require(adapter.totalAssets() < nav, "loss missing");
    }
    function testUnauthorizedAndZeroAmounts() public {
        vm.prank(address(0xB0B)); vm.expectRevert(BaseYieldAdapter.Unauthorized.selector); adapter.deposit(U);
        vm.prank(address(0xB0B)); vm.expectRevert(BaseYieldAdapter.Unauthorized.selector); adapter.withdraw(U);
        vm.expectRevert(BaseYieldAdapter.ZeroAmount.selector); adapter.deposit(0);
        vm.expectRevert(BaseYieldAdapter.ZeroAmount.selector); adapter.withdraw(0);
    }
    function testBadReturnRollsBackDepositAndWithdrawal() public {
        uint256 balance = token.balanceOf(address(this));
        externalVault.faults(true, false, false);
        vm.expectRevert(SparkYieldAdapter.UnexpectedShares.selector); adapter.deposit(U);
        eq(token.balanceOf(address(this)), balance); eq(adapter.positionShares(), 0);
        eq(token.allowance(address(adapter), address(externalVault)), 0);
        externalVault.faults(false, false, false); adapter.deposit(100 * U);
        externalVault.faults(true, false, false);
        vm.expectRevert(SparkYieldAdapter.UnexpectedShares.selector); adapter.withdraw(U);
        eq(adapter.positionShares(), 100e18); eq(adapter.totalAssets(), 100 * U);
        eq(token.balanceOf(address(this)), balance - 100 * U);
    }
    function testQuoteAndExecutionFailuresFailClosed() public {
        adapter.deposit(100 * U);
        externalVault.faults(false, true, false);
        vm.expectRevert(); adapter.totalAssets();
        vm.expectRevert(); adapter.maxWithdraw();
        externalVault.faults(false, false, true);
        vm.expectRevert(); adapter.deposit(U);
        vm.expectRevert(); adapter.withdraw(U);
        eq(adapter.totalAssets(), 100 * U); eq(adapter.positionShares(), 100e18);
    }
    function testFuzzShareNAVAndExactCash(uint256 a, uint256 g, uint256 w) public {
        a = 1 + a % (1000 * U);
        g %= 100 * U;
        adapter.deposit(a);
        token.mint(address(externalVault), g);
        eq(adapter.totalAssets(), externalVault.convertToAssets(adapter.positionShares()));
        w = 1 + w % adapter.maxWithdraw();
        uint256 beforeBalance = token.balanceOf(address(this));
        uint256 beforeNAV = adapter.totalAssets();
        adapter.withdraw(w);
        eq(token.balanceOf(address(this)), beforeBalance + w);
        uint256 afterNAV = adapter.totalAssets();
        require(beforeNAV >= afterNAV + w && beforeNAV - afterNAV - w <= 1, "rounding");
        eq(token.allowance(address(adapter), address(externalVault)), 0);
    }
}
