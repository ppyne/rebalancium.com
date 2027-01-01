// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {IERC4626} from "@openzeppelin/contracts/interfaces/IERC4626.sol";
import {ERC4626} from "@openzeppelin/contracts/token/ERC20/extensions/ERC4626.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {MorphoV1YieldAdapter} from "../adapters/MorphoV1YieldAdapter.sol";
import {BaseYieldAdapter} from "../adapters/BaseYieldAdapter.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {ManagedRUSDCVault} from "../ManagedRUSDCVault.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {TestBase} from "./TestBase.sol";

/// @dev ERC-4626 test double with real integer rounding, cap, liquidity and faults.
contract MockMorphoV1 is ERC4626 {
    uint256 public cap = type(uint256).max;
    uint256 public liquidity = type(uint256).max;
    bool public badReturn;
    bool public failQuote;

    constructor(IERC20 token) ERC20("Mock Morpho V1","mmUSDC") ERC4626(token) {}
    function limits(uint256 c, uint256 l) external { cap = c; liquidity = l; }
    function faults(bool bad, bool quote) external { badReturn = bad; failQuote = quote; }
    function totalAssets() public view override returns (uint256) {
        require(!failQuote, "quote fault");
        return super.totalAssets();
    }
    function maxDeposit(address) public view override returns (uint256) { return cap; }
    function maxWithdraw(address who) public view override returns (uint256) {
        return Math.min(liquidity, super.maxWithdraw(who));
    }
    function deposit(uint256 assets, address receiver) public override returns (uint256) {
        uint256 shares = super.deposit(assets, receiver);
        return badReturn ? shares + 1 : shares;
    }
}

contract MorphoV1YieldAdapterTest is TestBase {
    uint256 constant U = 1e6;
    MockUSDC token;
    MockMorphoV1 externalVault;
    MorphoV1YieldAdapter adapter;
    ManagedRUSDCVault vault;
    TreasuryManager manager;

    function setUp() public {
        token = new MockUSDC(6);
        externalVault = new MockMorphoV1(token);
        adapter = new MorphoV1YieldAdapter(token, address(this), externalVault);
        token.mint(address(this), 10000 * U);
        token.approve(address(adapter), type(uint256).max);
    }

    function seedGain() private {
        token.approve(address(externalVault), 1000 * U);
        externalVault.deposit(1000 * U, address(this));
        token.mint(address(externalVault), 100 * U);
    }

    function setupManaged() private {
        vault = new ManagedRUSDCVault(token, address(this));
        manager = new TreasuryManager(token, address(vault));
        vault.bindTreasury(manager);
        adapter = new MorphoV1YieldAdapter(token, address(manager), externalVault);
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](1);
        p[0] = TreasuryManager.Allocation(adapter, 9000, 1000 * U);
        vault.configureTreasury(p, 1000);
        token.approve(address(vault), 1000 * U);
        vault.deposit(1000 * U, address(this));
        vault.fundTreasury(1000 * U);
    }

    function testIdentityAndExactTransferAtInitialRate() public {
        eq(adapter.asset(), address(token)); eq(adapter.vault(), address(this));
        eq(address(adapter.morpho()), address(externalVault));
        adapter.deposit(100 * U);
        eq(adapter.positionShares(), 100 * U); eq(adapter.totalAssets(), 100 * U);
        eq(token.balanceOf(address(adapter)), 0);
        eq(token.allowance(address(adapter), address(externalVault)), 0);
        adapter.withdraw(40 * U);
        eq(adapter.positionShares(), 60 * U); eq(adapter.totalAssets(), 60 * U);
        adapter.withdraw(60 * U);
        eq(adapter.totalAssets(), 0); eq(adapter.positionShares(), 0);
        vm.expectRevert(MorphoV1YieldAdapter.InvalidMorpho.selector);
        new MorphoV1YieldAdapter(token, address(this), IERC4626(address(0)));
        MockMorphoV1 other = new MockMorphoV1(new MockUSDC(6));
        vm.expectRevert(MorphoV1YieldAdapter.InvalidMorpho.selector);
        new MorphoV1YieldAdapter(token, address(this), other);
    }

    function testActualShareNAVGainLossAndLiquidity() public {
        adapter.deposit(100 * U);
        token.mint(address(externalVault), 10 * U);
        uint256 nav = externalVault.convertToAssets(adapter.positionShares());
        eq(adapter.totalAssets(), nav); require(nav > 100 * U, "no gain");
        externalVault.limits(3 * U, 20 * U);
        eq(adapter.maxDeposit(), 3 * U); eq(adapter.maxWithdraw(), 20 * U);
        vm.expectRevert(); adapter.deposit(3 * U + 1);
        vm.expectRevert(); adapter.withdraw(20 * U + 1);
        token.mint(address(adapter), 5 * U);
        eq(adapter.maxWithdraw(), 25 * U); eq(adapter.totalAssets(), nav + 5 * U);
        uint256 shares = adapter.positionShares();
        adapter.withdraw(4 * U); eq(adapter.positionShares(), shares);
        token.burn(address(externalVault), 20 * U);
        require(adapter.totalAssets() < nav, "no loss");
        externalVault.faults(false, true);
        vm.expectRevert(); adapter.totalAssets();
        vm.expectRevert(); adapter.maxWithdraw();
    }

    function testUnauthorizedAndBadReturnAtomic() public {
        vm.prank(address(0xB0B)); vm.expectRevert(BaseYieldAdapter.Unauthorized.selector); adapter.deposit(U);
        vm.prank(address(0xB0B)); vm.expectRevert(BaseYieldAdapter.Unauthorized.selector); adapter.withdraw(U);
        externalVault.faults(true, false);
        uint256 balance = token.balanceOf(address(this));
        vm.expectRevert(MorphoV1YieldAdapter.UnexpectedShares.selector); adapter.deposit(U);
        eq(token.balanceOf(address(this)), balance); eq(adapter.positionShares(), 0);
        eq(token.allowance(address(adapter), address(externalVault)), 0);
    }

    function testZeroSharesRejected() public {
        token.approve(address(externalVault), U);
        externalVault.deposit(U, address(this));
        token.mint(address(externalVault), 1000 * U);
        vm.expectRevert(MorphoV1YieldAdapter.ZeroShares.selector); adapter.deposit(1);
    }

    function testManagedExactAndBoundedRounding() public {
        seedGain(); setupManaged();
        uint256 beforeNAV = vault.totalAssets();
        vm.expectRevert(); vault.rebalanceTreasury();
        eq(adapter.positionShares(), 0); eq(vault.totalAssets(), beforeNAV);
        vm.expectRevert(TreasuryManager.InvalidAdjustment.selector);
        vault.adjustTreasuryPosition(0, 500 * U, true, 3);
        vm.expectRevert(TreasuryManager.RoundingDriftExceeded.selector);
        vault.adjustTreasuryPosition(0, 500 * U, true, 0);
        vm.prank(address(0xB0B)); vm.expectRevert(ManagedRUSDCVault.UnauthorizedOperator.selector);
        vault.adjustTreasuryPosition(0, 500 * U, true, 2);
        vault.adjustTreasuryPosition(0, 500 * U, true, 2);
        require(adapter.positionShares() > 0, "no external shares");
        require(vault.totalAssets() <= beforeNAV && beforeNAV - vault.totalAssets() <= 2, "drift");
        eq(vault.totalAssets(), manager.totalAssets());
        eq(vault.totalSupply(), 1000 * 1e18);
        eq(token.allowance(address(manager), address(adapter)), 0);
        eq(token.allowance(address(adapter), address(externalVault)), 0);
        token.mint(address(externalVault), 100 * U);
        require(vault.totalAssets() > beforeNAV, "gain not reflected");
        vault.setPaused(true);
        vm.expectRevert(ManagedRUSDCVault.VaultPaused.selector);
        vault.adjustTreasuryPosition(0, U, true, 2);
        uint256 beforeExit = vault.totalAssets();
        vault.adjustTreasuryPosition(0, 50 * U, false, 2);
        require(beforeExit >= vault.totalAssets() && beforeExit - vault.totalAssets() <= 2, "exit drift");
        vault.recoverTreasuryIdle(50 * U);
        uint256 beforeHolderExit = vault.totalAssets();
        vault.withdraw(50 * U, address(this), address(this));
        eq(vault.totalAssets(), beforeHolderExit - 50 * U);
    }

    function testAdjustmentCannotBypassTargetCashOrCap() public {
        setupManaged();
        vm.expectRevert(TreasuryManager.InvalidAdjustment.selector);
        vault.adjustTreasuryPosition(0, 901 * U, true, 2);
        vault.adjustTreasuryPosition(0, 900 * U, true, 0);
        eq(adapter.totalAssets(), 900 * U);
        vm.expectRevert(TreasuryManager.InvalidAdjustment.selector);
        vault.adjustTreasuryPosition(0, U, true, 2);
        vm.expectRevert(TreasuryManager.InvalidAdjustment.selector);
        vault.adjustTreasuryPosition(0, 901 * U, false, 2);
    }

    function testFuzzShareNAVEqualsExternalConversion(uint256 x, uint256 y) public {
        uint256 amount = (x % 10000 + 1) * U;
        adapter.deposit(amount);
        token.mint(address(externalVault), y % (amount + 1));
        eq(adapter.totalAssets(), externalVault.convertToAssets(adapter.positionShares()));
        uint256 assets = adapter.maxWithdraw();
        require(assets > 0, "zero liquidity");
        uint256 balance = token.balanceOf(address(this));
        adapter.withdraw(assets);
        eq(token.balanceOf(address(this)), balance + assets);
        eq(adapter.totalAssets(), externalVault.convertToAssets(adapter.positionShares()));
    }
}
