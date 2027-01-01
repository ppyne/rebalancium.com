// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {IYieldAdapter} from "../adapters/IYieldAdapter.sol";
import {BaseYieldAdapter} from "../adapters/BaseYieldAdapter.sol";
import {MockYieldAdapter} from "../mocks/MockYieldAdapter.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {TestBase} from "./TestBase.sol";

/// @dev Test-only, deliberately public harness; not a production treasury.
contract AdapterVaultHarness {
    function approve(IERC20 token, IYieldAdapter adapter, uint256 amount) external {
        require(token.approve(address(adapter), amount), "approve failed");
    }
    function deposit(IYieldAdapter adapter, uint256 amount) external { adapter.deposit(amount); }
    function withdraw(IYieldAdapter adapter, uint256 amount) external { adapter.withdraw(amount); }
}

/// @dev Test-only adversarial token: optionally charges one raw unit or calls
///      back through the vault during a transfer. Never a real underlying.
contract AdversarialAsset is ERC20 {
    bool private fee;
    IYieldAdapter private target;
    AdapterVaultHarness private controller;
    constructor() ERC20("Adversarial", "BAD") {}
    function decimals() public pure override returns (uint8) { return 6; }
    function mint(address to, uint256 assets) external { _mint(to, assets); }
    function setFee(bool value) external { fee = value; }
    function setCallback(IYieldAdapter target_, AdapterVaultHarness controller_) external {
        target = target_; controller = controller_;
    }
    function _update(address from, address to, uint256 value) internal override {
        if (from != address(0) && to != address(0) && value != 0) {
            if (address(target) != address(0)) controller.deposit(target, 1);
            if (fee) {
                super._update(from, to, value - 1);
                super._update(from, address(0), 1);
                return;
            }
        }
        super._update(from, to, value);
    }
}

/// @dev Test-only dishonest adapter: NAV/liquidity may overstate actual local
///      backing. Base must still reject a short withdrawal, atomically.
contract ShortWithdrawalAdapter is BaseYieldAdapter {
    constructor(IERC20 asset_, address vault_) BaseYieldAdapter(asset_, vault_) {}
    function _totalAssets() internal pure override returns (uint256) { return 100e6; }
    function _depositCapacity() internal pure override returns (uint256) { return 100e6; }
    function _liquidAssets() internal pure override returns (uint256) { return 200e6; }
    function _invest(uint256) internal override {}
    function _divest(uint256) internal override {}
}

contract YieldAdapterTest is TestBase {
    uint256 private constant U = 1e6;
    uint256 private constant START = 1000 * U;
    address private constant OUTSIDER = address(0xB0B);
    MockUSDC private token;
    MockYieldAdapter private adapter;
    AdapterVaultHarness private controller;
    event Deposited(address indexed vault, uint256 assets);
    event Withdrawn(address indexed vault, uint256 assets);

    function setUp() public {
        token = new MockUSDC(6);
        controller = new AdapterVaultHarness();
        adapter = new MockYieldAdapter(token, address(controller));
        token.mint(address(controller), START);
        controller.approve(token, adapter, type(uint256).max);
    }

    function testIdentityAndInitialQuotes() public {
        eq(adapter.asset(), address(token));
        eq(adapter.vault(), address(controller));
        eq(adapter.simulator(), address(this));
        eq(adapter.totalAssets(), 0);
        eq(adapter.maxDeposit(), type(uint256).max);
        eq(adapter.maxWithdraw(), 0);
        vm.expectRevert(BaseYieldAdapter.InvalidAsset.selector);
        new MockYieldAdapter(IERC20(address(0)), address(controller));
        vm.expectRevert(BaseYieldAdapter.InvalidAsset.selector);
        new MockYieldAdapter(IERC20(OUTSIDER), address(controller));
        vm.expectRevert(BaseYieldAdapter.InvalidVault.selector);
        new MockYieldAdapter(token, address(0));
        vm.expectRevert(BaseYieldAdapter.InvalidVault.selector);
        new MockYieldAdapter(token, OUTSIDER);
        vm.expectRevert(BaseYieldAdapter.InvalidVault.selector);
        new MockYieldAdapter(token, address(token));
    }

    function testVaultOnlyAndSimulatorOnly() public {
        vm.prank(OUTSIDER);
        vm.expectRevert(BaseYieldAdapter.Unauthorized.selector);
        adapter.deposit(U);
        controller.deposit(adapter, U);
        vm.prank(OUTSIDER);
        vm.expectRevert(BaseYieldAdapter.Unauthorized.selector);
        adapter.withdraw(U);
        vm.expectRevert(BaseYieldAdapter.Unauthorized.selector);
        adapter.withdraw(U); // Simulator itself has no withdrawal authority.
        vm.prank(OUTSIDER);
        vm.expectRevert(MockYieldAdapter.UnauthorizedSimulator.selector);
        adapter.setDepositCap(0);
        vm.prank(OUTSIDER);
        vm.expectRevert(MockYieldAdapter.UnauthorizedSimulator.selector);
        adapter.setLockedAssets(0);
        vm.prank(OUTSIDER);
        vm.expectRevert(MockYieldAdapter.UnauthorizedSimulator.selector);
        adapter.setFailures(true, true);
        vm.prank(OUTSIDER);
        vm.expectRevert(MockYieldAdapter.UnauthorizedSimulator.selector);
        adapter.setQuoteFailure(true);
        eq(adapter.totalAssets(), U);
    }

    function testExactDepositWithdrawalEventsAndAllowance() public {
        controller.approve(token, adapter, 100 * U);
        vm.expectRevert();
        controller.deposit(adapter, 100 * U + 1);
        eq(adapter.totalAssets(), 0);
        vm.expectEmit(true, false, false, true, address(adapter));
        emit Deposited(address(controller), 100 * U);
        controller.deposit(adapter, 100 * U);
        eq(token.balanceOf(address(controller)), START - 100 * U);
        eq(token.allowance(address(controller), address(adapter)), 0);
        eq(adapter.totalAssets(), 100 * U);
        eq(adapter.maxWithdraw(), 100 * U);
        vm.expectEmit(true, false, false, true, address(adapter));
        emit Withdrawn(address(controller), 40 * U);
        controller.withdraw(adapter, 40 * U);
        eq(adapter.totalAssets(), 60 * U);
        eq(token.balanceOf(address(controller)), START - 60 * U);
        controller.withdraw(adapter, 60 * U);
        eq(token.balanceOf(address(controller)), START);
        eq(adapter.totalAssets(), 0);
        eq(adapter.maxWithdraw(), 0);
    }

    function testZeroAmountsAndDepositCapacity() public {
        vm.expectRevert(BaseYieldAdapter.ZeroAmount.selector);
        controller.deposit(adapter, 0);
        vm.expectRevert(BaseYieldAdapter.ZeroAmount.selector);
        controller.withdraw(adapter, 0);
        adapter.setDepositCap(100 * U);
        eq(adapter.maxDeposit(), 100 * U);
        vm.expectRevert();
        controller.deposit(adapter, 100 * U + 1);
        eq(token.balanceOf(address(controller)), START);
        controller.deposit(adapter, 100 * U);
        eq(adapter.maxDeposit(), 0);
        adapter.setDepositCap(50 * U);
        eq(adapter.maxDeposit(), 0); // Lowering a cap cannot underflow.
        vm.expectRevert();
        controller.deposit(adapter, 1);
        controller.withdraw(adapter, 75 * U);
        eq(adapter.maxDeposit(), 25 * U);
    }

    function testGainLossAndIlliquidityAreDistinct() public {
        controller.deposit(adapter, 100 * U);
        token.mint(address(adapter), 10 * U);
        eq(adapter.totalAssets(), 110 * U);
        adapter.setLockedAssets(80 * U);
        eq(adapter.totalAssets(), 110 * U);
        eq(adapter.maxWithdraw(), 30 * U);
        vm.expectRevert();
        controller.withdraw(adapter, 30 * U + 1);
        eq(token.balanceOf(address(controller)), START - 100 * U);
        eq(adapter.totalAssets(), 110 * U);
        controller.withdraw(adapter, 30 * U);
        eq(adapter.totalAssets(), 80 * U);
        eq(adapter.maxWithdraw(), 0); // Liquidity is consumed, NAV still exists.
        token.burn(address(adapter), 20 * U);
        eq(adapter.totalAssets(), 60 * U);
        eq(adapter.maxWithdraw(), 0); // Lock may exceed backing after a loss.
        adapter.setLockedAssets(0);
        controller.withdraw(adapter, 60 * U);
        eq(token.balanceOf(address(controller)), START - 10 * U);
        eq(adapter.totalAssets(), 0);
    }

    function testCompleteLossAndRecoveryOfLiquidity() public {
        controller.deposit(adapter, 100 * U);
        adapter.setLockedAssets(100 * U);
        token.burn(address(adapter), 100 * U);
        eq(adapter.totalAssets(), 0);
        eq(adapter.maxWithdraw(), 0);
        vm.expectRevert();
        controller.withdraw(adapter, 1);
        token.mint(address(adapter), 10 * U);
        eq(adapter.totalAssets(), 10 * U);
        eq(adapter.maxWithdraw(), 0);
        adapter.setLockedAssets(0);
        controller.withdraw(adapter, 10 * U);
        eq(token.balanceOf(address(controller)), START - 90 * U);
    }

    function testProtocolFailureRevertsWholeOperation() public {
        controller.approve(token, adapter, 100 * U);
        adapter.setFailures(true, false);
        vm.expectRevert(MockYieldAdapter.SimulatedInvestFailure.selector);
        controller.deposit(adapter, 100 * U);
        eq(token.balanceOf(address(controller)), START);
        eq(token.allowance(address(controller), address(adapter)), 100 * U);
        eq(adapter.totalAssets(), 0);
        adapter.setFailures(false, true);
        controller.deposit(adapter, 100 * U);
        vm.expectRevert(MockYieldAdapter.SimulatedDivestFailure.selector);
        controller.withdraw(adapter, 100 * U);
        eq(adapter.totalAssets(), 100 * U);
        eq(token.balanceOf(address(controller)), START - 100 * U);
        adapter.setFailures(false, false);
        controller.withdraw(adapter, 100 * U);
        eq(token.balanceOf(address(controller)), START);
    }

    function testIndependentAdaptersCannotSpendEachOthersFunds() public {
        AdapterVaultHarness second = new AdapterVaultHarness();
        MockYieldAdapter other = new MockYieldAdapter(token, address(second));
        token.mint(address(second), START);
        second.approve(token, other, type(uint256).max);
        controller.deposit(adapter, 100 * U);
        second.deposit(other, 200 * U);
        vm.expectRevert(BaseYieldAdapter.Unauthorized.selector);
        second.withdraw(adapter, U);
        vm.expectRevert(BaseYieldAdapter.Unauthorized.selector);
        controller.withdraw(other, U);
        eq(adapter.totalAssets(), 100 * U);
        eq(other.totalAssets(), 200 * U);
    }

    function testUnavailableValuationFailsClosed() public {
        controller.deposit(adapter, 100 * U);
        adapter.setQuoteFailure(true);
        vm.expectRevert(MockYieldAdapter.SimulatedQuoteFailure.selector);
        adapter.totalAssets();
        vm.expectRevert(MockYieldAdapter.SimulatedQuoteFailure.selector);
        adapter.maxDeposit();
        vm.expectRevert(MockYieldAdapter.SimulatedQuoteFailure.selector);
        adapter.maxWithdraw();
        vm.expectRevert(MockYieldAdapter.SimulatedQuoteFailure.selector);
        controller.deposit(adapter, U);
        vm.expectRevert(MockYieldAdapter.SimulatedQuoteFailure.selector);
        controller.withdraw(adapter, U);
        eq(token.balanceOf(address(adapter)), 100 * U);
        eq(token.balanceOf(address(controller)), START - 100 * U);
        adapter.setQuoteFailure(false);
        eq(adapter.totalAssets(), 100 * U);
        controller.withdraw(adapter, 100 * U);
        eq(token.balanceOf(address(controller)), START);
    }

    function testMultipleAdaptersForSameVaultRemainSeparate() public {
        MockYieldAdapter other = new MockYieldAdapter(token, address(controller));
        controller.approve(token, other, type(uint256).max);
        controller.deposit(adapter, 300 * U);
        controller.deposit(other, 200 * U);
        token.mint(address(adapter), 10 * U);
        token.burn(address(other), 5 * U);
        adapter.setLockedAssets(300 * U);
        eq(adapter.totalAssets(), 310 * U);
        eq(other.totalAssets(), 195 * U);
        eq(adapter.maxWithdraw(), 10 * U);
        eq(other.maxWithdraw(), 195 * U);
        eq(token.balanceOf(address(controller)) + adapter.totalAssets() + other.totalAssets(), START + 5 * U);
        controller.withdraw(other, 100 * U);
        eq(adapter.totalAssets(), 310 * U);
        eq(other.totalAssets(), 95 * U);
        eq(token.balanceOf(address(controller)) + adapter.totalAssets() + other.totalAssets(), START + 5 * U);
    }

    function testFeeOnTransferRevertsDepositAndWithdrawal() public {
        AdversarialAsset bad = new AdversarialAsset();
        MockYieldAdapter testAdapter = new MockYieldAdapter(bad, address(controller));
        bad.mint(address(controller), START);
        controller.approve(bad, testAdapter, 100 * U);
        bad.setFee(true);
        vm.expectRevert(BaseYieldAdapter.UnexpectedAssetDelta.selector);
        controller.deposit(testAdapter, 100 * U);
        eq(bad.balanceOf(address(controller)), START);
        eq(bad.allowance(address(controller), address(testAdapter)), 100 * U);
        eq(testAdapter.totalAssets(), 0);
        bad.setFee(false);
        controller.deposit(testAdapter, 100 * U);
        bad.setFee(true);
        vm.expectRevert(BaseYieldAdapter.UnexpectedAssetDelta.selector);
        controller.withdraw(testAdapter, 50 * U);
        eq(testAdapter.totalAssets(), 100 * U);
        eq(bad.balanceOf(address(controller)), START - 100 * U);
    }

    function testReentrantTokenCallbackRevertsAtomically() public {
        AdversarialAsset bad = new AdversarialAsset();
        MockYieldAdapter testAdapter = new MockYieldAdapter(bad, address(controller));
        bad.mint(address(controller), START);
        controller.approve(bad, testAdapter, type(uint256).max);
        bad.setCallback(testAdapter, controller);
        vm.expectRevert(ReentrancyGuard.ReentrancyGuardReentrantCall.selector);
        controller.deposit(testAdapter, 100 * U);
        eq(testAdapter.totalAssets(), 0);
        eq(bad.balanceOf(address(controller)), START);
        bad.setCallback(IYieldAdapter(address(0)), controller);
        controller.deposit(testAdapter, 100 * U);
        bad.setCallback(testAdapter, controller);
        vm.expectRevert(ReentrancyGuard.ReentrancyGuardReentrantCall.selector);
        controller.withdraw(testAdapter, 100 * U);
        eq(testAdapter.totalAssets(), 100 * U);
        eq(bad.balanceOf(address(controller)), START - 100 * U);
    }

    function testOverstatedLiquidityCannotReturnNonexistentAssets() public {
        ShortWithdrawalAdapter short = new ShortWithdrawalAdapter(token, address(controller));
        eq(short.maxWithdraw(), 100 * U); // Capped by reported NAV.
        vm.expectRevert();
        controller.withdraw(short, U);
        eq(token.balanceOf(address(controller)), START);
        eq(token.balanceOf(address(short)), 0);
    }

    function testFuzzDepositGainLockAndWithdrawal(uint256 x, uint256 y, uint256 z, uint256 w) public {
        uint256 assets = x % START + 1;
        uint256 gain = y % START;
        controller.deposit(adapter, assets);
        token.mint(address(adapter), gain);
        uint256 backing = assets + gain;
        uint256 locked = z % (backing + 1);
        adapter.setLockedAssets(locked);
        uint256 liquid = backing - locked;
        eq(adapter.maxWithdraw(), liquid);
        uint256 out = w % (liquid + 1);
        if (out != 0) controller.withdraw(adapter, out);
        eq(adapter.totalAssets() + out, backing);
        eq(adapter.maxWithdraw(), liquid - out);
        eq(token.balanceOf(address(controller)) + adapter.totalAssets(), START + gain);
    }

    function testFuzzLossAndWithdrawalConserveBacking(uint256 x, uint256 y, uint256 z) public {
        uint256 assets = x % START + 1;
        uint256 loss = y % (assets + 1);
        controller.deposit(adapter, assets);
        token.burn(address(adapter), loss);
        uint256 backing = assets - loss;
        uint256 out = z % (backing + 1);
        if (out != 0) controller.withdraw(adapter, out);
        eq(adapter.totalAssets() + out, backing);
        eq(token.balanceOf(address(controller)) + adapter.totalAssets(), START - loss);
        eq(adapter.maxWithdraw(), backing - out);
    }
}
