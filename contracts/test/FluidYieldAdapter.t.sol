// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {ERC4626} from "@openzeppelin/contracts/token/ERC20/extensions/ERC4626.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {FluidYieldAdapter, IFluidLendingToken, IFluidLiquidityView, FluidTokenData} from "../adapters/FluidYieldAdapter.sol";
import {BaseYieldAdapter} from "../adapters/BaseYieldAdapter.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {TestBase} from "./TestBase.sol";

contract MockFluidLiquidity is IFluidLiquidityView {
    mapping(bytes32 => uint256) public data;
    constructor() { data[bytes32(uint256(1))] = 1; }
    function set(bytes32 key, uint256 value) external { data[key] = value; }
    function readFromStorage(bytes32 key) external view returns (uint256) { return data[key]; }
}

/// @dev ERC-4626 double for the fToken interface and independently mocked shared cash.
contract MockFluidToken is ERC4626 {
    address public liquidity;
    uint256 public capacity = type(uint256).max;
    uint256 public withdrawalLimit = type(uint256).max;
    uint256 public minDeposit = 2;
    bool public badReturn;
    bool public failQuote;
    bool public failExecution;
    constructor(IERC20 token, address liquidity_) ERC20("Mock Fluid", "fUSDC") ERC4626(token) {
        liquidity = liquidity_;
    }
    function setLiquidity(address next) external { liquidity = next; }
    function limits(uint256 c, uint256 l, uint256 m) external { capacity = c; withdrawalLimit = l; minDeposit = m; }
    function faults(bool bad, bool quote, bool execution) external { badReturn = bad; failQuote = quote; failExecution = execution; }
    function getData() external view returns (FluidTokenData memory) {
        require(!failQuote, "rate unavailable");
        return FluidTokenData(liquidity, address(0), address(0), address(0), address(0),
            false, totalAssets(), 1e12, 1e12);
    }
    function maxDeposit(address) public view override returns (uint256) { return capacity; }
    function maxWithdraw(address who) public view override returns (uint256) {
        return Math.min(withdrawalLimit, super.maxWithdraw(who));
    }
    function deposit(uint256 assets, address receiver, uint256 minShares) external returns (uint256) {
        require(!failExecution && assets >= minDeposit && minShares == previewDeposit(assets), "invalid execution");
        uint256 shares = super.deposit(assets, receiver);
        return badReturn ? shares + 1 : shares;
    }
    function withdraw(uint256 assets, address receiver, address owner, uint256 maxShares) external returns (uint256) {
        require(!failExecution && maxShares == previewWithdraw(assets), "invalid execution");
        uint256 shares = super.withdraw(assets, receiver, owner);
        return badReturn ? shares + 1 : shares;
    }
}

contract FluidYieldAdapterTest is TestBase {
    uint256 constant U = 1e6;
    MockUSDC token;
    MockFluidLiquidity liquidity;
    MockFluidToken externalVault;
    FluidYieldAdapter adapter;
    function setUp() public {
        token = new MockUSDC(6);
        liquidity = new MockFluidLiquidity();
        externalVault = new MockFluidToken(token, address(liquidity));
        adapter = new FluidYieldAdapter(token, address(this), IFluidLendingToken(address(externalVault)), liquidity);
        token.mint(address(this), 10000 * U);
        token.mint(address(liquidity), 10000 * U);
        token.approve(address(adapter), type(uint256).max);
    }
    function testIdentityAndExactSupplyWithdrawal() public {
        eq(adapter.asset(), address(token)); eq(adapter.vault(), address(this));
        eq(address(adapter.fluid()), address(externalVault)); eq(address(adapter.liquidity()), address(liquidity));
        eq(adapter.minimumDeposit(), 2);
        adapter.deposit(100 * U);
        eq(adapter.totalAssets(), 100 * U); eq(adapter.positionShares(), 100 * U);
        eq(token.allowance(address(adapter), address(externalVault)), 0);
        adapter.withdraw(40 * U);
        eq(adapter.totalAssets(), 60 * U); eq(adapter.positionShares(), 60 * U);
        adapter.withdraw(60 * U);
        eq(adapter.totalAssets(), 0); eq(adapter.positionShares(), 0);
    }
    function testInvalidUnderlyingAndSharedLiquidityIdentity() public {
        vm.expectRevert(FluidYieldAdapter.InvalidFluid.selector);
        new FluidYieldAdapter(token, address(this), IFluidLendingToken(address(0)), liquidity);
        MockFluidToken other = new MockFluidToken(new MockUSDC(6), address(liquidity));
        vm.expectRevert(FluidYieldAdapter.InvalidFluid.selector);
        new FluidYieldAdapter(token, address(this), IFluidLendingToken(address(other)), liquidity);
        MockFluidLiquidity wrong = new MockFluidLiquidity();
        vm.expectRevert(FluidYieldAdapter.InvalidFluid.selector);
        new FluidYieldAdapter(token, address(this), IFluidLendingToken(address(externalVault)), wrong);
        externalVault.setLiquidity(address(wrong));
        vm.expectRevert(FluidYieldAdapter.InvalidFluid.selector); adapter.totalAssets();
    }
    function testMinDepositAndCapacity() public {
        externalVault.limits(10 * U, type(uint256).max, 5 * U);
        eq(adapter.maxDeposit(), 10 * U);
        vm.expectRevert(); adapter.deposit(5 * U - 1);
        vm.expectRevert(); adapter.deposit(10 * U + 1);
        adapter.deposit(5 * U);
        externalVault.limits(4 * U, type(uint256).max, 5 * U);
        eq(adapter.maxDeposit(), 0);
    }
    function testGainLossAndSharedLiquidityBounds() public {
        adapter.deposit(100 * U);
        uint256 shares = adapter.positionShares();
        token.mint(address(externalVault), 10 * U);
        uint256 nav = externalVault.convertToAssets(shares);
        require(nav > 100 * U, "gain missing"); eq(adapter.totalAssets(), nav);
        externalVault.limits(type(uint256).max, 20 * U, 2);
        eq(adapter.maxWithdraw(), 20 * U);
        token.burn(address(liquidity), 9990 * U);
        eq(adapter.maxWithdraw(), 10 * U); eq(adapter.totalAssets(), nav);
        vm.expectRevert(); adapter.withdraw(10 * U + 1);
        token.mint(address(adapter), 5 * U);
        eq(adapter.maxWithdraw(), 15 * U);
        adapter.withdraw(4 * U); eq(adapter.positionShares(), shares);
        token.burn(address(externalVault), 20 * U);
        require(adapter.totalAssets() < nav, "loss missing");
    }
    function testIndependentPauseModesAndIdleExit() public {
        adapter.deposit(100 * U);
        liquidity.set(adapter.tokenConfigSlot(), uint256(1) << 252);
        eq(adapter.maxDeposit(), 0); eq(adapter.maxWithdraw(), 100 * U);
        liquidity.set(adapter.tokenConfigSlot(), uint256(2) << 252);
        require(adapter.maxDeposit() > 0, "supply closed"); eq(adapter.maxWithdraw(), 0);
        liquidity.set(adapter.tokenConfigSlot(), 0);
        liquidity.set(adapter.supplyConfigSlot(), uint256(3) << 254);
        eq(adapter.maxDeposit(), 0); eq(adapter.maxWithdraw(), 100 * U);
        liquidity.set(adapter.supplyConfigSlot(), uint256(1) << 254);
        require(adapter.maxDeposit() > 0, "supply closed"); eq(adapter.maxWithdraw(), 0);
        liquidity.set(adapter.supplyConfigSlot(), uint256(2) << 254);
        eq(adapter.maxDeposit(), 0); eq(adapter.maxWithdraw(), 0);
        liquidity.set(adapter.supplyConfigSlot(), 0);
        liquidity.set(bytes32(uint256(1)), 2);
        eq(adapter.maxDeposit(), 0); eq(adapter.maxWithdraw(), 0); eq(adapter.totalAssets(), 100 * U);
        token.mint(address(adapter), U);
        eq(adapter.maxWithdraw(), U); adapter.withdraw(U);
        vm.expectRevert(); adapter.withdraw(U);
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
        vm.expectRevert(FluidYieldAdapter.UnexpectedShares.selector); adapter.deposit(U);
        eq(token.balanceOf(address(this)), balance); eq(adapter.positionShares(), 0);
        eq(token.allowance(address(adapter), address(externalVault)), 0);
        externalVault.faults(false, false, false); adapter.deposit(100 * U);
        externalVault.faults(true, false, false);
        vm.expectRevert(FluidYieldAdapter.UnexpectedShares.selector); adapter.withdraw(U);
        eq(adapter.positionShares(), 100 * U); eq(adapter.totalAssets(), 100 * U);
    }
    function testQuoteAndExecutionFailuresFailClosed() public {
        adapter.deposit(100 * U);
        externalVault.faults(false, true, false);
        vm.expectRevert(); adapter.totalAssets();
        vm.expectRevert(); adapter.maxWithdraw();
        vm.expectRevert(); adapter.maxDeposit();
        externalVault.faults(false, false, true);
        vm.expectRevert(); adapter.deposit(U);
        vm.expectRevert(); adapter.withdraw(U);
        eq(adapter.totalAssets(), 100 * U); eq(adapter.positionShares(), 100 * U);
    }
    function testFuzzShareNAVAndExactCash(uint256 a, uint256 g, uint256 w) public {
        a = 10 + a % (1000 * U);
        g %= 100 * U;
        adapter.deposit(a);
        token.mint(address(externalVault), g);
        eq(adapter.totalAssets(), externalVault.convertToAssets(adapter.positionShares()));
        w = 1 + w % adapter.maxWithdraw();
        uint256 beforeBalance = token.balanceOf(address(this));
        adapter.withdraw(w);
        eq(token.balanceOf(address(this)), beforeBalance + w);
        eq(adapter.totalAssets(), externalVault.convertToAssets(adapter.positionShares()));
        eq(token.allowance(address(adapter), address(externalVault)), 0);
    }
}
