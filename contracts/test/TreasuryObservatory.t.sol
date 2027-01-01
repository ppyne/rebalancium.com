// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {TestBase} from "./TestBase.sol";
import {MockMorphoV1} from "./MorphoV1YieldAdapter.t.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {MockYieldAdapter} from "../mocks/MockYieldAdapter.sol";
import {MorphoV1YieldAdapter} from "../adapters/MorphoV1YieldAdapter.sol";
import {ManagedRUSDCVault} from "../ManagedRUSDCVault.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {TreasuryObservatory} from "../observatory/TreasuryObservatory.sol";

contract TreasuryObservatoryTest is TestBase {
    uint256 constant U = 1e6;
    MockUSDC token;
    ManagedRUSDCVault vault;
    TreasuryManager manager;
    TreasuryObservatory observer;
    MockYieldAdapter a;
    MockYieldAdapter b;
    MockYieldAdapter c;
    address constant EXECUTOR = address(0xB0B);
    address constant GUARDIAN = address(0xA11CE);

    function setUp() public {
        token = new MockUSDC(6);
        vault = new ManagedRUSDCVault(token, address(this));
        manager = new TreasuryManager(token, address(vault));
        vault.bindTreasury(manager);
        observer = new TreasuryObservatory(vault);
        a = new MockYieldAdapter(token, address(manager));
        b = new MockYieldAdapter(token, address(manager));
        c = new MockYieldAdapter(token, address(manager));
        a.setLiquidityGroup(bytes32(uint256(1)));
        b.setLiquidityGroup(bytes32(uint256(1)));
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](3);
        p[0] = TreasuryManager.Allocation(a, 4000, 1000 * U);
        p[1] = TreasuryManager.Allocation(b, 3000, 1000 * U);
        p[2] = TreasuryManager.Allocation(c, 2000, 1000 * U);
        vault.configureTreasury(p, 1000);
        token.mint(address(this), 1000 * U);
        token.approve(address(vault), 1000 * U);
        vault.deposit(1000 * U, address(this));
        vault.fundTreasury(1000 * U);
        vault.rebalanceTreasury();
    }

    function testSnapshotCashFlowsNAVAndSharedLiquidity() public {
        token.mint(address(a), 80 * U);
        token.burn(address(b), 30 * U);
        vault.adjustTreasuryPosition(1, 10 * U, false, 0);
        vault.recoverTreasuryIdle(10 * U);
        (TreasuryObservatory.Overview memory o, TreasuryObservatory.Position[] memory p) = observer.observe();
        eq(o.status, 31); eq(o.vaultNAV, 1050 * U); eq(o.managerNAV, 1040 * U);
        eq(o.vaultIdle, 10 * U); eq(o.managerIdle, 100 * U);
        eq(o.availableLiquidity, 790 * U);
        eq(o.totalShares, 1000e18); eq(o.oneShareValue, 1049999);
        eq(o.blockNumber, block.number); eq(o.timestamp, block.timestamp);
        eq(o.configurationNonce, manager.configurationNonce());
        eq(p.length, 3); eq(p[0].status, 1023); eq(p[1].status, 1023);
        eq(p[0].supplied, 400 * U); eq(p[0].recalled, 0);
        eq(p[0].pnlMagnitude, 80 * U); require(p[0].pnlNonnegative);
        eq(p[1].supplied, 300 * U); eq(p[1].recalled, 10 * U);
        eq(p[1].nav, 260 * U); eq(p[1].pnlMagnitude, 30 * U); require(!p[1].pnlNonnegative);
        eq(p[0].automaticLiquidity, 480 * U); eq(p[1].automaticLiquidity, 0);
        eq(p[0].targetAssets, 416 * U); eq(p[0].currentWeightBps, 4615);
        eq(p[2].automaticLiquidity, 200 * U);
    }

    function testQuoteOutageIsNotZeroNAV() public {
        a.setQuoteFailure(true);
        (TreasuryObservatory.Overview memory o, TreasuryObservatory.Position[] memory p) = observer.observe();
        eq(o.status, 0);
        eq(o.managerIdle, 100 * U); eq(o.totalShares, 1000e18);
        eq(p[0].status & observer.POSITION_NAV_OK(), 0);
        eq(p[0].status & observer.POSITION_PNL_OK(), 0);
        eq(p[0].supplied, 400 * U);
        eq(p[1].nav, 300 * U);
        require((p[1].status & observer.POSITION_NAV_OK()) != 0);
        eq(p[1].status & observer.POSITION_TARGET_OK(), 0);
        eq(p[1].automaticLiquidity, 0);
    }

    function testExecutionRevertRollsBackFlowsAndRetiredFlowHistory() public {
        a.setFailures(false, true);
        vm.expectRevert(); vault.adjustTreasuryPosition(0, U, false, 0);
        (uint256 supplied, uint256 recalled) = manager.positionFlows(address(a));
        eq(supplied, 400 * U); eq(recalled, 0);
        a.setFailures(false, false);
        vault.adjustTreasuryPosition(0, 400 * U, false, 0);
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](2);
        p[0] = TreasuryManager.Allocation(b, 3000, 1000 * U);
        p[1] = TreasuryManager.Allocation(c, 2000, 1000 * U);
        vault.configureTreasury(p, 5000);
        (supplied, recalled) = manager.positionFlows(address(a));
        eq(supplied, 400 * U); eq(recalled, 400 * U);
        eq(manager.allocationCount(), 2);
    }

    function testZeroNAVExternalClaimCannotBeRegisteredOrRemoved() public {
        MockMorphoV1 externalVault = new MockMorphoV1(token);
        MorphoV1YieldAdapter m = new MorphoV1YieldAdapter(token, address(manager), externalVault);
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](4);
        p[0] = manager.allocation(0); p[1] = manager.allocation(1); p[2] = manager.allocation(2);
        p[3] = TreasuryManager.Allocation(m, 0, 1000 * U);
        token.mint(address(this), U); token.approve(address(externalVault), U);
        externalVault.deposit(U, address(m));
        token.burn(address(externalVault), U);
        eq(m.totalAssets(), 0); eq(m.positionUnits(), U); require(m.hasPosition());
        vm.expectRevert(); vault.configureTreasury(p, 1000);

        MockMorphoV1 ext2 = new MockMorphoV1(token);
        MorphoV1YieldAdapter m2 = new MorphoV1YieldAdapter(token, address(manager), ext2);
        p[3] = TreasuryManager.Allocation(m2, 0, 1000 * U);
        vault.configureTreasury(p, 1000);
        token.mint(address(this), U); token.approve(address(ext2), U);
        ext2.deposit(U, address(m2)); token.burn(address(ext2), U);
        TreasuryManager.Allocation[] memory shorter = new TreasuryManager.Allocation[](3);
        for (uint256 i; i < 3; ++i) shorter[i] = p[i];
        vm.expectRevert(); vault.configureTreasury(shorter, 1000);
        eq(manager.allocationCount(), 4);
        (, TreasuryObservatory.Position[] memory rows) = observer.observe();
        require(rows[3].hasPosition); eq(rows[3].externalUnits, U); eq(rows[3].nav, 0);
    }

    function testRoleSeparationAndIncidentRecovery() public {
        vm.expectRevert(); vault.setExecutionOperator(EXECUTOR);
        vault.setPaused(true);
        vault.setExecutionOperator(EXECUTOR);
        vm.expectRevert(); vault.setGuardian(EXECUTOR);
        vault.setGuardian(GUARDIAN);
        vault.setPaused(false);
        vm.prank(GUARDIAN); vm.expectRevert(); vault.recoverTreasuryIdle(U);
        vm.prank(GUARDIAN); vm.expectRevert(); vault.rebalanceTreasury();
        vm.prank(GUARDIAN); vault.setPaused(true);
        a.setQuoteFailure(true);
        vm.prank(GUARDIAN); vault.recoverTreasuryIdle(10 * U);
        eq(token.balanceOf(address(vault)), 10 * U);
        eq(vault.totalSupply(), 1000e18);
        vm.prank(GUARDIAN); vm.expectRevert(); vault.setPaused(false);
        vm.expectRevert(); vault.setPaused(false);
        a.setQuoteFailure(false);
        vault.setPaused(false);
        vm.expectRevert(); vault.fundTreasury(U);
        vm.prank(EXECUTOR); vault.fundTreasury(10 * U);
        vm.prank(EXECUTOR); vault.rebalanceTreasury();
        (TreasuryObservatory.Overview memory o,) = observer.observe();
        eq(o.governance, address(this)); eq(o.guardian, GUARDIAN); eq(o.executor, EXECUTOR);
        require(!o.paused); eq(o.vaultNAV, 1000 * U);
    }
}
