// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {IYieldAdapter} from "../adapters/IYieldAdapter.sol";
import {BaseYieldAdapter} from "../adapters/BaseYieldAdapter.sol";
import {MockYieldAdapter} from "../mocks/MockYieldAdapter.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {TestBase} from "./TestBase.sol";

/// @dev Deliberately unrestricted test-only stand-in for the future vault.
contract TreasuryVaultHarness {
    function approve(IERC20 token, TreasuryManager manager, uint256 amount) external {
        require(token.approve(address(manager), amount), "approve failed");
    }
    function configure(TreasuryManager manager, TreasuryManager.Allocation[] calldata next, uint16 idle) external {
        manager.configure(next, idle);
    }
    function fund(TreasuryManager manager, uint256 amount) external { manager.fund(amount); }
    function returnIdle(TreasuryManager manager, uint256 amount) external { manager.returnIdle(amount); }
    function rebalance(TreasuryManager manager) external returns (uint256, uint256, bool) { return manager.rebalance(); }
}

/// @dev Deliberately faulty local-only adapter. Reports one extra raw unit
///      when funded, or invokes a transient accounting read in its hook.
contract FaultyTreasuryAdapter is BaseYieldAdapter {
    bool private immutable readDuringOperation;
    constructor(IERC20 token, address manager, bool read_) BaseYieldAdapter(token, manager) { readDuringOperation = read_; }
    function _totalAssets() internal view override returns (uint256) {
        uint256 actual = IERC20(asset).balanceOf(address(this));
        return !readDuringOperation && actual != 0 ? actual + 1 : actual;
    }
    function _depositCapacity() internal pure override returns (uint256) { return type(uint256).max; }
    function _liquidAssets() internal view override returns (uint256) { return IERC20(asset).balanceOf(address(this)); }
    function _invest(uint256) internal view override {
        if (readDuringOperation) TreasuryManager(vault).totalAssets();
    }
    function _divest(uint256) internal override {}
}

/// @dev Test-only nonstandard ERC-20 used to exercise exact balance checks.
contract TreasuryFeeAsset is ERC20 {
    bool public fee;
    constructor() ERC20("Test fee asset", "BAD") {}
    function decimals() public pure override returns (uint8) { return 6; }
    function mint(address to, uint256 amount) external { _mint(to, amount); }
    function setFee(bool value) external { fee = value; }
    function _update(address from, address to, uint256 amount) internal override {
        if (fee && from != address(0) && to != address(0) && amount != 0) {
            super._update(from, to, amount - 1);
            super._update(from, address(0), 1);
        } else super._update(from, to, amount);
    }
}

contract TreasuryManagerTest is TestBase {
    uint256 private constant U = 1e6;
    uint256 private constant START = 1000 * U;
    uint256 private constant MAX = type(uint256).max;
    address private constant OUTSIDER = address(0xB0B);
    MockUSDC private token;
    TreasuryVaultHarness private controller;
    TreasuryManager private manager;
    MockYieldAdapter private a;
    MockYieldAdapter private b;
    MockYieldAdapter private c;
    event Rebalanced(uint256 totalAssets, uint256 idleAssets, uint256 withdrawn, uint256 deposited, bool effectiveTargetsMet);

    function setUp() public {
        token = new MockUSDC(6);
        controller = new TreasuryVaultHarness();
        manager = new TreasuryManager(token, address(controller));
        a = new MockYieldAdapter(token, address(manager));
        b = new MockYieldAdapter(token, address(manager));
        c = new MockYieldAdapter(token, address(manager));
        token.mint(address(controller), START);
        controller.approve(token, manager, MAX);
    }

    function three(uint16 wa, uint16 wb, uint16 wc, uint256 capA, uint256 capB, uint256 capC)
        private view returns (TreasuryManager.Allocation[] memory p)
    {
        p = new TreasuryManager.Allocation[](3);
        p[0] = TreasuryManager.Allocation(a, wa, capA);
        p[1] = TreasuryManager.Allocation(b, wb, capB);
        p[2] = TreasuryManager.Allocation(c, wc, capC);
    }

    function configure(uint16 wa, uint16 wb, uint16 wc, uint16 idle) private {
        controller.configure(manager, three(wa, wb, wc, MAX, MAX, MAX), idle);
    }

    function fund(uint256 amount) private { controller.fund(manager, amount); }
    function rebalance() private returns (uint256, uint256, bool) { return controller.rebalance(manager); }
    function idleBalance() private view returns (uint256) { return token.balanceOf(address(manager)); }
    function assertAllowancesCleared() private view {
        eq(token.allowance(address(manager), address(a)), 0);
        eq(token.allowance(address(manager), address(b)), 0);
        eq(token.allowance(address(manager), address(c)), 0);
    }
    function assertBacking(uint256 expected) private view {
        eq(manager.totalAssets(), expected);
        eq(idleBalance() + token.balanceOf(address(a)) + token.balanceOf(address(b)) + token.balanceOf(address(c)), expected);
    }

    function testIdentityAndInitialIdleConfiguration() public {
        eq(address(manager.asset()), address(token));
        eq(manager.vault(), address(controller));
        eq(manager.idleWeightBps(), 10_000);
        eq(manager.allocationCount(), 0);
        eq(manager.totalAssets(), 0);
        vm.expectRevert(TreasuryManager.InvalidAsset.selector);
        new TreasuryManager(IERC20(address(0)), address(controller));
        vm.expectRevert(TreasuryManager.InvalidVault.selector);
        new TreasuryManager(token, OUTSIDER);
        vm.expectRevert(TreasuryManager.InvalidVault.selector);
        new TreasuryManager(token, address(token));
        fund(100 * U);
        (uint256 withdrawn, uint256 deposited, bool met) = rebalance();
        eq(withdrawn, 0); eq(deposited, 0); require(met, "all idle");
        eq(manager.totalAssets(), 100 * U);
        eq(manager.snapshot().idleTarget, 100 * U);
    }

    function testOnlyVaultAndExactIdleTransfers() public {
        TreasuryManager.Allocation[] memory p = three(4000, 3000, 2000, MAX, MAX, MAX);
        vm.prank(OUTSIDER);
        vm.expectRevert(TreasuryManager.Unauthorized.selector);
        manager.configure(p, 1000);
        vm.expectRevert(TreasuryManager.Unauthorized.selector);
        manager.fund(U);
        vm.expectRevert(TreasuryManager.Unauthorized.selector);
        manager.returnIdle(U);
        vm.expectRevert(TreasuryManager.Unauthorized.selector);
        manager.rebalance();
        vm.expectRevert(TreasuryManager.ZeroAmount.selector);
        fund(0);
        vm.expectRevert(TreasuryManager.ZeroAmount.selector);
        controller.returnIdle(manager, 0);
        controller.approve(token, manager, 100 * U);
        vm.expectRevert();
        fund(100 * U + 1);
        fund(100 * U);
        eq(token.balanceOf(address(controller)), START - 100 * U);
        eq(token.allowance(address(controller), address(manager)), 0);
        eq(manager.totalAssets(), 100 * U);
        vm.expectRevert(TreasuryManager.InsufficientIdle.selector);
        controller.returnIdle(manager, 100 * U + 1);
        controller.returnIdle(manager, 40 * U);
        eq(manager.totalAssets(), 60 * U);
        eq(token.balanceOf(address(controller)), START - 60 * U);
    }

    function testRejectInvalidWeightsDuplicateAndIdentity() public {
        TreasuryManager.Allocation[] memory p = three(4000, 3000, 2000, MAX, MAX, MAX);
        vm.expectRevert(TreasuryManager.InvalidWeights.selector);
        controller.configure(manager, p, 999);
        p[1].adapter = a;
        vm.expectRevert();
        controller.configure(manager, p, 1000);
        MockYieldAdapter foreign = new MockYieldAdapter(token, address(controller));
        p[1].adapter = foreign;
        vm.expectRevert();
        controller.configure(manager, p, 1000);
        MockUSDC otherAsset = new MockUSDC(6);
        MockYieldAdapter wrongAsset = new MockYieldAdapter(otherAsset, address(manager));
        p[1].adapter = wrongAsset;
        vm.expectRevert();
        controller.configure(manager, p, 1000);
        p[1].adapter = IYieldAdapter(OUTSIDER);
        vm.expectRevert();
        controller.configure(manager, p, 1000);
        TreasuryManager.Allocation[] memory tooMany = new TreasuryManager.Allocation[](9);
        vm.expectRevert(TreasuryManager.TooManyAdapters.selector);
        controller.configure(manager, tooMany, 10_000);
        eq(manager.configurationNonce(), 0);
        eq(manager.allocationCount(), 0);
    }

    function testCannotRemoveFundedOrRegisterPrefundedPosition() public {
        token.mint(address(a), 1);
        vm.expectRevert();
        configure(4000, 3000, 2000, 1000);
        token.burn(address(a), 1);
        configure(4000, 3000, 2000, 1000);
        fund(START);
        rebalance();
        TreasuryManager.Allocation[] memory empty = new TreasuryManager.Allocation[](0);
        vm.expectRevert();
        controller.configure(manager, empty, 10_000);
        eq(manager.allocationCount(), 3);
        configure(0, 0, 0, 10_000);
        rebalance();
        controller.configure(manager, empty, 10_000);
        eq(manager.allocationCount(), 0);
        eq(manager.totalAssets(), START);
        eq(idleBalance(), START);
    }

    function testFixedWeightsAndDeterministicNoop() public {
        configure(4000, 3000, 2000, 1000);
        eq(manager.configurationNonce(), 1);
        eq(manager.allocationCount(), 3);
        TreasuryManager.Allocation memory position = manager.allocation(0);
        eq(address(position.adapter), address(a)); eq(position.weightBps, 4000);
        fund(START);
        vm.expectEmit(false, false, false, true, address(manager));
        emit Rebalanced(START, 100 * U, 0, 900 * U, true);
        (uint256 withdrawn, uint256 deposited, bool met) = rebalance();
        eq(withdrawn, 0); eq(deposited, 900 * U); require(met, "targets not met");
        eq(a.totalAssets(), 400 * U); eq(b.totalAssets(), 300 * U); eq(c.totalAssets(), 200 * U);
        eq(idleBalance(), 100 * U); assertBacking(START); assertAllowancesCleared();
        (withdrawn, deposited, met) = rebalance();
        eq(withdrawn, 0); eq(deposited, 0); require(met, "idempotence");
    }

    function testReweightWithdrawBeforeDepositAndPreserveNAV() public {
        configure(4000, 3000, 2000, 1000);
        fund(START); rebalance();
        configure(1000, 5000, 3000, 1000);
        (uint256 withdrawn, uint256 deposited, bool met) = rebalance();
        eq(withdrawn, 300 * U); eq(deposited, 300 * U); require(met, "targets not met");
        eq(a.totalAssets(), 100 * U); eq(b.totalAssets(), 500 * U); eq(c.totalAssets(), 300 * U);
        eq(idleBalance(), 100 * U); assertBacking(START); assertAllowancesCleared();
    }

    function testGainAndLossChangeTargetsWithoutDoubleCounting() public {
        configure(4000, 3000, 2000, 1000);
        fund(START); rebalance();
        token.mint(address(a), 80 * U);
        token.burn(address(b), 30 * U);
        assertBacking(1050 * U);
        (uint256 withdrawn, uint256 deposited, bool met) = rebalance();
        eq(withdrawn, 60 * U); eq(deposited, 55 * U); require(met, "targets not met");
        eq(a.totalAssets(), 420 * U); eq(b.totalAssets(), 315 * U); eq(c.totalAssets(), 210 * U);
        eq(idleBalance(), 105 * U); assertBacking(1050 * U);
    }

    function testManagerCapsAndAdapterCapacityLeaveCashIdle() public {
        controller.configure(manager, three(4000, 3000, 2000, 200 * U, MAX, MAX), 1000);
        c.setDepositCap(100 * U);
        fund(START);
        (uint256 withdrawn, uint256 deposited, bool met) = rebalance();
        eq(withdrawn, 0); eq(deposited, 600 * U); require(!met, "capacity blocked target");
        eq(a.totalAssets(), 200 * U); eq(b.totalAssets(), 300 * U); eq(c.totalAssets(), 100 * U);
        eq(idleBalance(), 400 * U); assertBacking(START); assertAllowancesCleared();
        c.setDepositCap(MAX);
        (, deposited, met) = rebalance();
        eq(deposited, 100 * U); require(met, "effective capped targets");
        eq(idleBalance(), 300 * U);
        controller.configure(manager, three(4000, 3000, 2000, 50 * U, MAX, MAX), 1000);
        (withdrawn, deposited, met) = rebalance();
        eq(withdrawn, 150 * U); eq(deposited, 0); require(met, "lower cap exit");
        eq(a.totalAssets(), 50 * U); eq(idleBalance(), 450 * U);
    }

    function testIlliquidExitProRataDeficitsAndIdleReserve() public {
        configure(10_000, 0, 0, 0);
        fund(START); rebalance();
        a.setLockedAssets(700 * U);
        configure(0, 6000, 3000, 1000);
        (uint256 withdrawn, uint256 deposited, bool met) = rebalance();
        eq(withdrawn, 300 * U); eq(deposited, 200 * U - 1); require(!met, "locked target unmet");
        eq(a.totalAssets(), 700 * U);
        eq(b.totalAssets(), 133_333_333); eq(c.totalAssets(), 66_666_666);
        eq(idleBalance(), 100 * U + 1); assertBacking(START); assertAllowancesCleared();
        a.setLockedAssets(0);
        (withdrawn, deposited, met) = rebalance();
        eq(withdrawn, 700 * U); eq(deposited, 700 * U + 1); require(met, "liquidity recovered");
        eq(a.totalAssets(), 0); eq(b.totalAssets(), 600 * U); eq(c.totalAssets(), 300 * U);
        eq(idleBalance(), 100 * U); assertBacking(START);
    }

    function testCannotMeetIdleReserveWhenCompletelyLocked() public {
        configure(10_000, 0, 0, 0);
        fund(START); rebalance();
        a.setLockedAssets(START);
        configure(0, 5000, 3000, 2000);
        (uint256 w, uint256 d, bool met) = rebalance();
        eq(w, 0); eq(d, 0); require(!met, "idle reserve unavailable");
        eq(idleBalance(), 0); eq(a.totalAssets(), START); assertBacking(START);
        vm.expectRevert(TreasuryManager.InsufficientIdle.selector);
        controller.returnIdle(manager, U);
    }

    function testRoundingLeavesDustIdle() public {
        configure(3333, 3334, 0, 3333);
        fund(3);
        rebalance();
        TreasuryManager.Snapshot memory s = manager.snapshot();
        eq(s.idleTarget, 1); eq(s.targets[0], 0); eq(s.targets[1], 1);
        eq(s.idle, 2); eq(s.total, 3); eq(b.totalAssets(), 1);
    }

    function testUnavailableNAVFailsClosedButKnownIdleCanReturn() public {
        configure(4000, 3000, 2000, 1000); fund(START); rebalance();
        b.setQuoteFailure(true);
        vm.expectRevert(MockYieldAdapter.SimulatedQuoteFailure.selector);
        manager.totalAssets();
        vm.expectRevert(MockYieldAdapter.SimulatedQuoteFailure.selector);
        rebalance();
        vm.expectRevert(MockYieldAdapter.SimulatedQuoteFailure.selector);
        configure(0, 0, 0, 10_000);
        controller.returnIdle(manager, 10 * U);
        eq(idleBalance(), 90 * U);
        b.setQuoteFailure(false);
        assertBacking(990 * U);
    }

    function testUnexpectedExecutionFailureRollsBackEarlierWithdrawals() public {
        configure(10_000, 0, 0, 0); fund(START); rebalance();
        configure(0, 5000, 5000, 0);
        c.setFailures(true, false);
        vm.expectRevert(MockYieldAdapter.SimulatedInvestFailure.selector);
        rebalance();
        eq(a.totalAssets(), START); eq(b.totalAssets(), 0); eq(c.totalAssets(), 0);
        eq(idleBalance(), 0); assertBacking(START); assertAllowancesCleared();
        c.setFailures(false, false);
        rebalance();
        eq(b.totalAssets(), 500 * U); eq(c.totalAssets(), 500 * U);
    }

    function testRejectUnexpectedPositionDeltaAndReadDuringRebalance() public {
        fund(START);
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](1);
        FaultyTreasuryAdapter faulty = new FaultyTreasuryAdapter(token, address(manager), false);
        p[0] = TreasuryManager.Allocation(faulty, 10_000, MAX);
        controller.configure(manager, p, 0);
        vm.expectRevert(); rebalance();
        eq(idleBalance(), START); eq(token.balanceOf(address(faulty)), 0);
        eq(token.allowance(address(manager), address(faulty)), 0);
        FaultyTreasuryAdapter reading = new FaultyTreasuryAdapter(token, address(manager), true);
        p[0].adapter = reading;
        controller.configure(manager, p, 0);
        vm.expectRevert(TreasuryManager.Busy.selector); rebalance();
        eq(idleBalance(), START); eq(token.balanceOf(address(reading)), 0);
        eq(token.allowance(address(manager), address(reading)), 0);
    }

    function testFundAndReturnIdleRejectTransferFees() public {
        TreasuryFeeAsset bad = new TreasuryFeeAsset();
        TreasuryManager other = new TreasuryManager(bad, address(controller));
        bad.mint(address(controller), START);
        controller.approve(bad, other, MAX);
        bad.setFee(true);
        vm.expectRevert(TreasuryManager.UnexpectedAssetDelta.selector);
        controller.fund(other, 100 * U);
        eq(bad.balanceOf(address(controller)), START); eq(other.totalAssets(), 0);
        bad.setFee(false); controller.fund(other, 100 * U);
        bad.setFee(true);
        vm.expectRevert(TreasuryManager.UnexpectedAssetDelta.selector);
        controller.returnIdle(other, 100 * U);
        eq(other.totalAssets(), 100 * U);
        eq(bad.balanceOf(address(controller)), START - 100 * U);
    }

    function testCompleteLossAndEmptyRebalance() public {
        configure(10_000, 0, 0, 0);
        fund(START); rebalance();
        token.burn(address(a), START);
        a.setLockedAssets(START);
        assertBacking(0);
        (uint256 w, uint256 d, bool met) = rebalance();
        eq(w, 0); eq(d, 0); require(met, "zero-backed targets");
        // This manager has no share liabilities. Recapitalization policy belongs
        // to the future integrated vault, not this stand-alone controller.
    }

    function testFuzzInitialWeightsAndCaps(uint256 rawAssets, uint256 x, uint256 y, uint256 cap) public {
        uint256 assets = rawAssets % START + 1;
        uint16 wa = uint16(x % 10_001);
        uint16 wb = uint16(y % (10_001 - uint256(wa)));
        uint16 idle = uint16(10_000 - uint256(wa) - uint256(wb));
        controller.configure(manager, three(wa, wb, 0, cap % (assets + 1), MAX, MAX), idle);
        fund(assets);
        (,, bool met) = rebalance();
        require(met, "fully liquid capped targets");
        TreasuryManager.Snapshot memory s = manager.snapshot();
        require(s.idle >= s.idleTarget, "idle reserve");
        eq(s.positions[0], s.targets[0]); eq(s.positions[1], s.targets[1]); eq(s.positions[2], 0);
        assertBacking(assets); assertAllowancesCleared();
    }

    function testFuzzLockedReallocationConservesBacking(uint256 rawAssets, uint256 rawLock, uint256 x, uint256 y) public {
        uint256 assets = rawAssets % START + 1;
        configure(10_000, 0, 0, 0); fund(assets); rebalance();
        uint256 locked = rawLock % (assets + 1);
        a.setLockedAssets(locked);
        uint16 wb = uint16(x % 10_001);
        uint16 wc = uint16(y % (10_001 - uint256(wb)));
        configure(0, wb, wc, uint16(10_000 - uint256(wb) - uint256(wc)));
        rebalance();
        TreasuryManager.Snapshot memory s = manager.snapshot();
        eq(s.positions[0], locked);
        require(s.positions[1] <= s.targets[1] && s.positions[2] <= s.targets[2], "overinvestment");
        uint256 available = assets - locked;
        require(s.idle >= (available < s.idleTarget ? available : s.idleTarget), "idle reserve spent");
        assertBacking(assets); assertAllowancesCleared();
    }

    function testFuzzRepeatedRebalances(uint256 seed) public {
        configure(5000, 4000, 0, 1000);
        fund(START); rebalance();
        uint256 expected = START;
        for (uint256 i; i < 4; ++i) {
            seed = uint256(keccak256(abi.encode(seed, i)));
            uint256 gain = seed % (50 * U + 1);
            uint256 loss = (seed >> 32) % (b.totalAssets() + 1);
            token.mint(address(a), gain); token.burn(address(b), loss);
            expected = expected + gain - loss;
            a.setLockedAssets((seed >> 64) % (a.totalAssets() + 1));
            randomizeConfig(seed, expected);
            rebalance();
            assertBacking(expected); assertAllowancesCleared();
        }
    }

    function randomizeConfig(uint256 seed, uint256 expected) private {
        uint16 wa = uint16((seed >> 96) % 10_001);
        uint16 wb = uint16((seed >> 128) % (10_001 - uint256(wa)));
        uint16 wc = uint16((seed >> 160) % (10_001 - uint256(wa) - uint256(wb)));
        uint16 idle = uint16(10_000 - uint256(wa) - uint256(wb) - uint256(wc));
        uint256 cap = (seed >> 192) % (expected + 1);
        controller.configure(manager, three(wa, wb, wc, cap, MAX, MAX), idle);
    }

    function testFuzzGainLossRebalanceConservesNAV(uint256 x, uint256 y, uint256 z) public {
        uint256 assets = x % START + 1;
        configure(5000, 4000, 0, 1000); fund(assets); rebalance();
        uint256 gain = y % START;
        uint256 loss = z % (b.totalAssets() + 1);
        token.mint(address(a), gain); token.burn(address(b), loss);
        uint256 nav = assets + gain - loss;
        (,, bool met) = rebalance(); require(met, "liquid positions must reach targets");
        assertBacking(nav); assertAllowancesCleared();
    }
}
