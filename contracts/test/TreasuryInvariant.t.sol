// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {ManagedRUSDCVault} from "../ManagedRUSDCVault.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {MockYieldAdapter} from "../mocks/MockYieldAdapter.sol";
import {TestBase} from "./TestBase.sol";

/// @dev Stateful test harness: only these bounded operations are fuzzed.
///      Ghost NAV is independent of protocol quote arithmetic.
contract TreasuryInvariantHandler is TestBase {
    uint256 constant U = 1e6;
    address constant ALICE = address(0xA11CE);
    address constant BOB = address(0xB0B);
    MockUSDC public token;
    ManagedRUSDCVault public vault;
    TreasuryManager public manager;
    MockYieldAdapter[5] public positions;
    uint256 public ghostNAV;
    uint256 public deposited;
    uint256 public withdrawn;
    uint256 public gains;
    uint256 public losses;
    uint256 public callCount;

    constructor() {
        token = new MockUSDC(6);
        vault = new ManagedRUSDCVault(token, address(this));
        manager = new TreasuryManager(token, address(vault));
        vault.bindTreasury(manager);
        for (uint256 i; i < 5; ++i) positions[i] = new MockYieldAdapter(token, address(manager));
        bytes32 shared = keccak256("shared reserve");
        positions[0].setLiquidityGroup(shared);
        positions[1].setLiquidityGroup(shared);
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](5);
        for (uint256 i; i < 5; ++i) p[i] = TreasuryManager.Allocation(positions[i], 1800, type(uint256).max);
        vault.configureTreasury(p, 1000);
        _deposit(ALICE, 1000 * U);
        vault.fundTreasury(1000 * U);
        vault.rebalanceTreasury();
    }
    function _who(uint256 n) private pure returns (address) { return n % 2 == 0 ? ALICE : BOB; }
    function _deposit(address who, uint256 assets) private {
        token.mint(who, assets);
        vm.prank(who); token.approve(address(vault), assets);
        vm.prank(who); vault.deposit(assets, who);
        ghostNAV += assets; deposited += assets;
    }
    function issue(uint256 n, uint256 amount) external {
        ++callCount;
        address who = _who(n);
        amount = 1 + amount % (1000 * U);
        if (vault.maxDeposit(who) == 0 || vault.previewDeposit(amount) == 0) return;
        _deposit(who, amount);
    }
    function exitAssets(uint256 n, uint256 amount) external {
        ++callCount;
        address who = _who(n);
        uint256 max = vault.maxWithdraw(who);
        if (max == 0) return;
        amount = 1 + amount % max;
        vm.prank(who); vault.withdraw(amount, who, who);
        ghostNAV -= amount; withdrawn += amount;
    }
    function exitShares(uint256 n, uint256 amount) external {
        ++callCount;
        address who = _who(n);
        uint256 max = vault.maxRedeem(who);
        if (max == 0) return;
        amount = 1 + amount % max;
        vm.prank(who); uint256 assets = vault.redeem(amount, who, who);
        ghostNAV -= assets; withdrawn += assets;
    }
    function transferShares(uint256 n, uint256 amount) external {
        ++callCount;
        address from = _who(n); address to = _who(n ^ 1);
        uint256 max = vault.balanceOf(from);
        if (max == 0) return;
        vm.prank(from); vault.transfer(to, 1 + amount % max);
    }
    function fund(uint256 amount) external {
        ++callCount;
        uint256 idle = token.balanceOf(address(vault));
        if (idle == 0 || vault.paused()) return;
        vault.fundTreasury(1 + amount % idle);
    }
    function recall(uint256 amount) external {
        ++callCount;
        (,uint256 liquid) = manager.liquiditySnapshot();
        if (liquid == 0) return;
        vault.recallTreasuryLiquidity(1 + amount % liquid);
    }
    function rebalance() external {
        ++callCount;
        if (!vault.paused()) vault.rebalanceTreasury();
    }
    function reweight(uint256 seed, uint256 capSeed) external {
        ++callCount;
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](5);
        uint256 remaining = 10000;
        for (uint256 i; i < 5; ++i) {
            uint256 w = uint256(keccak256(abi.encode(seed,i))) % (remaining + 1);
            remaining -= w;
            uint256 cap = uint256(keccak256(abi.encode(capSeed,i))) % (2000 * U + 1);
            p[i] = TreasuryManager.Allocation(positions[i], uint16(w), cap);
        }
        vault.configureTreasury(p, uint16(remaining));
    }
    function changeConditions(uint256 n, uint256 locked, uint256 min, uint256 cap) external {
        ++callCount;
        MockYieldAdapter p = positions[n % 5];
        p.setLockedAssets(locked % (1000 * U + 1));
        p.setMinimumDeposit(1 + min % (100 * U));
        p.setDepositCap(cap % (2000 * U + 1));
    }
    function gain(uint256 n, uint256 amount) external {
        ++callCount;
        amount %= 100 * U + 1;
        token.mint(address(positions[n % 5]), amount);
        ghostNAV += amount; gains += amount;
    }
    function loss(uint256 n, uint256 amount) external {
        ++callCount;
        address p = address(positions[n % 5]);
        amount %= token.balanceOf(p) + 1;
        token.burn(p, amount); ghostNAV -= amount; losses += amount;
    }
    function pause(bool value) external {
        ++callCount; vault.setPaused(value);
    }
    function quoteIncident(uint256 n, uint256 amount) external {
        ++callCount;
        MockYieldAdapter p = positions[n % 5];
        p.setQuoteFailure(true);
        (bool ok,) = address(vault).staticcall(abi.encodeCall(vault.totalAssets, ()));
        require(!ok && vault.maxDeposit(ALICE) == 0 && vault.maxWithdraw(ALICE) == 0, "fail closed");
        uint256 idle = token.balanceOf(address(manager));
        if (idle != 0) vault.recoverTreasuryIdle(1 + amount % idle);
        p.setQuoteFailure(false);
        require(vault.totalAssets() == ghostNAV, "incident NAV");
    }
    function assertAccounting() external view {
        uint256 idleV = token.balanceOf(address(vault));
        uint256 idleM = token.balanceOf(address(manager));
        uint256 expected = idleV + idleM;
        uint256 expectedLiquidity = idleV + idleM;
        uint256 sharedMax;
        uint256 weightSum = manager.idleWeightBps();
        for (uint256 i; i < 5; ++i) {
            MockYieldAdapter p = positions[i];
            uint256 bal = token.balanceOf(address(p));
            require(p.totalAssets() == bal, "adapter NAV");
            expected += bal;
            uint256 locked = p.lockedAssets();
            uint256 q = bal > locked ? bal - locked : 0;
            if (i < 2) sharedMax = Math.max(sharedMax,q);
            else expectedLiquidity += q;
            TreasuryManager.Allocation memory a = manager.allocation(i);
            require(address(a.adapter) == address(p), "registry");
            weightSum += a.weightBps;
            require(token.allowance(address(manager),address(p)) == 0, "residual allowance");
        }
        expectedLiquidity += sharedMax;
        require(expected == ghostNAV && vault.totalAssets() == ghostNAV &&
            manager.totalAssets() + idleV == ghostNAV, "aggregate NAV");
        require(deposited + gains == ghostNAV + withdrawn + losses, "ghost conservation");
        require(vault.totalSupply() == vault.balanceOf(ALICE) + vault.balanceOf(BOB), "share conservation");
        require(vault.availableLiquidity() == expectedLiquidity && expectedLiquidity <= ghostNAV, "group liquidity");
        require(vault.maxWithdraw(ALICE) <= expectedLiquidity && vault.maxWithdraw(BOB) <= expectedLiquidity, "holder liquidity");
        require(token.allowance(address(vault),address(manager)) == 0 && weightSum == 10000, "approval/weights");
        if (vault.paused()) require(vault.maxDeposit(ALICE) == 0 && vault.maxMint(BOB) == 0, "pause");
    }
}

contract TreasuryInvariantTest {
    TreasuryInvariantHandler private handler;
    function setUp() public { handler = new TreasuryInvariantHandler(); }
    // Forge's invariant target interface, avoiding additional forge-std dependency.
    function targetContracts() external view returns (address[] memory targets) {
        targets = new address[](1); targets[0] = address(handler);
    }
    function invariant_AccountingLiquidityRightsAndApprovals() public view {
        handler.assertAccounting();
    }
}
