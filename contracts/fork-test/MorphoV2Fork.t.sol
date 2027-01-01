// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC4626} from "@openzeppelin/contracts/interfaces/IERC4626.sol";
import {ManagedRUSDCVault} from "../ManagedRUSDCVault.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {MorphoV2YieldAdapter, IMorphoVaultV2} from "../adapters/MorphoV2YieldAdapter.sol";
import {ForkVm} from "./MorphoV1Fork.t.sol";

/// @dev Explicit fork profile ONLY. Forge local EVM state, no actual transactions.
///      The test credits only its own synthetic USDC balance via storage writes,
///      not protocol cash or the external vault. No real token is minted or moved.
abstract contract MorphoV2ForkBase {
    ForkVm internal constant vm = ForkVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    IERC20 internal constant USDC = IERC20(0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913);
    IMorphoVaultV2 internal constant PRIME = IMorphoVaultV2(0xbeef0e0834849aCC03f0089F01f4F1Eeb06873C9);
    IMorphoVaultV2 internal constant HIGH_YIELD = IMorphoVaultV2(0xbeeff7aE5E00Aae3Db302e4B0d8C883810a58100);
    address internal constant PRIME_ROUTE = 0xfDd31Cdf6712c47A4e67037D9F2E35587f5404C0;
    address internal constant HIGH_YIELD_ROUTE = 0xfaAF20a032Aefada97278C165345B6bE1AfC18c2;
    uint256 internal constant U = 1e6;
    event log_named_uint(string key, uint256 val);

    // Discover the balance slot through actual USDC storage accesses rather
    // than hard-coding a proxy layout. Restore every failed probe immediately.
    function creditLocalUSDC(uint256 amount) internal {
        uint256 originalBalance = USDC.balanceOf(address(this));
        if (originalBalance == amount) return;
        vm.record();
        USDC.balanceOf(address(this));
        (bytes32[] memory reads,) = vm.accesses(address(USDC));
        for (uint256 i; i < reads.length; ++i) {
            bytes32 old = vm.load(address(USDC), reads[i]);
            if (old != bytes32(originalBalance)) continue;
            vm.store(address(USDC), reads[i], bytes32(amount));
            (bool ok, bytes memory data) = address(USDC).staticcall(
                abi.encodeCall(IERC20.balanceOf, (address(this))));
            if (ok && data.length == 32 && abi.decode(data,(uint256)) == amount) return;
            vm.store(address(USDC), reads[i], old);
        }
        revert("could not identify fork balance slot");
    }

    ManagedRUSDCVault internal vault;
    TreasuryManager internal manager;
    MorphoV2YieldAdapter internal adapter;
    IMorphoVaultV2 internal externalVault;

    function exercise(IMorphoVaultV2 target, address route) internal {
        externalVault = target;
        require(block.chainid == 8453, "run only on Base fork");
        require(externalVault.asset() == address(USDC), "unexpected V2 asset");
        require(externalVault.liquidityAdapter() == route, "reference route changed");
        require(externalVault.maxDeposit(address(this)) == 0, "V2 max assumption changed");
        creditLocalUSDC(100 * U);
        vault = new ManagedRUSDCVault(USDC, address(this));
        manager = new TreasuryManager(USDC, address(vault));
        vault.bindTreasury(manager);
        adapter = new MorphoV2YieldAdapter(USDC, address(manager), externalVault, route);
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](1);
        p[0] = TreasuryManager.Allocation(adapter, 9000, 100 * U);
        vault.configureTreasury(p, 1000);
        require(USDC.approve(address(vault),100 * U));
        vault.deposit(100 * U, address(this));
        vault.fundTreasury(100 * U);
        require(adapter.maxDeposit() >= 50 * U, "fork V2 capacity unavailable");
        vault.adjustTreasuryPosition(0, 50 * U, true, 2);
        require(adapter.positionShares() > 0, "no V2 shares");
        require(adapter.totalAssets() == externalVault.convertToAssets(externalVault.balanceOf(address(adapter))), "NAV mismatch");
        require(vault.totalAssets() == manager.totalAssets(), "aggregate mismatch");
        require(USDC.allowance(address(adapter),address(externalVault)) == 0, "persistent allowance");
        require(adapter.maxWithdraw() >= 10 * U, "fork V2 liquidity unavailable");
        vault.adjustTreasuryPosition(0, 10 * U, false, 2);
        vault.recoverTreasuryIdle(10 * U);
        uint256 beforeNAV = vault.totalAssets();
        vault.withdraw(10 * U, address(this), address(this));
        require(USDC.balanceOf(address(this)) == 10 * U, "cash exit mismatch");
        require(vault.totalAssets() == beforeNAV - 10 * U, "exit NAV mismatch");
    }

    function testDepositExitAndSevenDayAccrual() public virtual {
        require(externalVault.firstTotalAssets() == 0, "V2 transient accrual not cleared");
        uint256 sharesBefore = adapter.positionShares();
        uint256 supplyBefore = vault.totalSupply();
        uint256 navBeforeWarp = vault.totalAssets();
        vm.warp(block.timestamp + 7 days);
        uint256 navAfterWarp = vault.totalAssets();
        require(adapter.positionShares() == sharesBefore && vault.totalSupply() == supplyBefore, "share count changed");
        require(adapter.totalAssets() == externalVault.convertToAssets(sharesBefore), "accrued NAV mismatch");
        require(navAfterWarp == manager.totalAssets(), "aggregate accrued NAV mismatch");
        require(navAfterWarp > navBeforeWarp, "no accrued gain at reference block");
        emit log_named_uint("NAV before seven-day local warp (raw USDC)", navBeforeWarp);
        emit log_named_uint("NAV after seven-day local warp (raw USDC)", navAfterWarp);
    }

}

contract MorphoV2PrimeForkTest is MorphoV2ForkBase {
    function setUp() public { exercise(PRIME, PRIME_ROUTE); }
}
contract MorphoV2HighYieldForkTest is MorphoV2ForkBase {
    function setUp() public { exercise(HIGH_YIELD, HIGH_YIELD_ROUTE); }
}

contract MorphoV2CombinedForkTest is MorphoV2ForkBase {
    MorphoV2YieldAdapter internal second;

    function setUp() public {
        require(block.chainid == 8453, "run only on Base fork");
        creditLocalUSDC(100 * U);
        vault = new ManagedRUSDCVault(USDC, address(this));
        manager = new TreasuryManager(USDC, address(vault));
        vault.bindTreasury(manager);
        adapter = new MorphoV2YieldAdapter(USDC, address(manager), PRIME, PRIME_ROUTE);
        second = new MorphoV2YieldAdapter(USDC, address(manager), HIGH_YIELD, HIGH_YIELD_ROUTE);
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](2);
        p[0] = TreasuryManager.Allocation(adapter, 4500, 100 * U);
        p[1] = TreasuryManager.Allocation(second, 4500, 100 * U);
        vault.configureTreasury(p, 1000);
        require(USDC.approve(address(vault),100 * U));
        vault.deposit(100 * U, address(this));
        vault.fundTreasury(100 * U);
        vault.adjustTreasuryPosition(0, 40 * U, true, 2);
        vault.adjustTreasuryPosition(1, 40 * U, true, 2);
        require(adapter.positionShares() > 0 && second.positionShares() > 0, "missing shares");
    }

    function testDepositExitAndSevenDayAccrual() public override {
        require(PRIME.firstTotalAssets() == 0 && HIGH_YIELD.firstTotalAssets() == 0, "transient state");
        require(adapter.liquidityGroup() == second.liquidityGroup(), "Morpho shared group");
        uint256 q1 = adapter.maxWithdraw();
        uint256 q2 = second.maxWithdraw();
        require(q1 > 0 && q2 > 0, "missing liquidity");
        require(vault.availableLiquidity() == USDC.balanceOf(address(vault)) +
            USDC.balanceOf(address(manager)) + (q1 > q2 ? q1 : q2), "shared liquidity double counted");
        uint256 beforeNAV = vault.totalAssets();
        uint256 primeShares = adapter.positionShares();
        uint256 highShares = second.positionShares();
        uint256 supply = vault.totalSupply();
        vm.warp(block.timestamp + 7 days);
        uint256 afterNAV = vault.totalAssets();
        require(afterNAV > beforeNAV, "no accrued gain");
        require(afterNAV == USDC.balanceOf(address(vault)) + USDC.balanceOf(address(manager))
            + PRIME.convertToAssets(primeShares) + HIGH_YIELD.convertToAssets(highShares), "combined NAV");
        require(adapter.positionShares() == primeShares && second.positionShares() == highShares
            && vault.totalSupply() == supply, "share count changed");
        emit log_named_uint("Combined NAV before seven-day local warp (raw USDC)", beforeNAV);
        emit log_named_uint("Combined NAV after seven-day local warp (raw USDC)", afterNAV);
        vault.adjustTreasuryPosition(0, 5 * U, false, 2);
        vault.adjustTreasuryPosition(1, 5 * U, false, 2);
        vault.recoverTreasuryIdle(10 * U);
        uint256 beforeExit = vault.totalAssets();
        vault.withdraw(10 * U, address(this), address(this));
        require(vault.totalAssets() == beforeExit - 10 * U, "combined exit NAV");
    }
}
