// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC4626} from "@openzeppelin/contracts/interfaces/IERC4626.sol";
import {ManagedRUSDCVault} from "../ManagedRUSDCVault.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {MorphoV1YieldAdapter} from "../adapters/MorphoV1YieldAdapter.sol";

interface ForkVm {
    function record() external;
    function warp(uint256 timestamp) external;
    function accesses(address target) external returns (bytes32[] memory reads, bytes32[] memory writes);
    function load(address target, bytes32 slot) external view returns (bytes32);
    function store(address target, bytes32 slot, bytes32 value) external;
}

/// @dev Explicit fork profile ONLY. Forge local EVM state, no actual transactions.
///      The test credits only its own synthetic USDC balance via storage writes,
///      not protocol cash or the external vault. No real token is minted or moved.
contract MorphoV1ForkTest {
    ForkVm private constant vm = ForkVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    IERC20 private constant USDC = IERC20(0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913);
    IERC4626 private constant V1 = IERC4626(0xBEEFE94c8aD530842bfE7d8B397938fFc1cb83b2);
    IERC4626 private constant V2 = IERC4626(0xbeef0e0834849aCC03f0089F01f4F1Eeb06873C9);
    uint256 private constant U = 1e6;
    event log_named_uint(string key, uint256 val);

    // Discover the balance slot through actual USDC storage accesses rather
    // than hard-coding a proxy layout. Restore every failed probe immediately.
    function creditLocalUSDC(uint256 amount) private {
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

    function testBaseV1DepositAndExactCashExit() public {
        require(block.chainid == 8453, "run only on Base fork");
        require(V1.asset() == address(USDC), "unexpected V1 asset");
        creditLocalUSDC(100 * U);
        ManagedRUSDCVault vault = new ManagedRUSDCVault(USDC, address(this));
        TreasuryManager manager = new TreasuryManager(USDC, address(vault));
        vault.bindTreasury(manager);
        MorphoV1YieldAdapter adapter = new MorphoV1YieldAdapter(USDC, address(manager), V1);
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](1);
        p[0] = TreasuryManager.Allocation(adapter, 9000, 100 * U);
        vault.configureTreasury(p, 1000);
        require(USDC.approve(address(vault),100 * U));
        vault.deposit(100 * U, address(this));
        vault.fundTreasury(100 * U);
        require(adapter.maxDeposit() >= 50 * U, "fork V1 capacity unavailable");
        vault.adjustTreasuryPosition(0, 50 * U, true, 2);
        require(adapter.positionShares() > 0, "no V1 shares");
        require(adapter.totalAssets() == V1.convertToAssets(V1.balanceOf(address(adapter))), "NAV mismatch");
        require(vault.totalAssets() == manager.totalAssets(), "aggregate mismatch");
        require(USDC.allowance(address(adapter),address(V1)) == 0, "persistent allowance");
        require(adapter.maxWithdraw() >= 10 * U, "fork V1 liquidity unavailable");
        vault.adjustTreasuryPosition(0, 10 * U, false, 2);
        vault.recoverTreasuryIdle(10 * U);
        uint256 beforeNAV = vault.totalAssets();
        vault.withdraw(10 * U, address(this), address(this));
        require(USDC.balanceOf(address(this)) == 10 * U, "cash exit mismatch");
        require(vault.totalAssets() == beforeNAV - 10 * U, "exit NAV mismatch");
        uint256 sharesBefore = adapter.positionShares();
        uint256 supplyBefore = vault.totalSupply();
        uint256 navBeforeWarp = vault.totalAssets();
        vm.warp(block.timestamp + 7 days);
        uint256 navAfterWarp = vault.totalAssets();
        require(adapter.positionShares() == sharesBefore && vault.totalSupply() == supplyBefore, "share count changed");
        require(adapter.totalAssets() == V1.convertToAssets(sharesBefore), "accrued NAV mismatch");
        require(navAfterWarp == manager.totalAssets(), "aggregate accrued NAV mismatch");
        emit log_named_uint("NAV before seven-day local warp (raw USDC)", navBeforeWarp);
        emit log_named_uint("NAV after seven-day local warp (raw USDC)", navAfterWarp);
    }

    function testBaseV2IsNotConventionalMaxInterface() public view {
        require(block.chainid == 8453, "run only on Base fork");
        require(V2.asset() == address(USDC), "unexpected V2 asset");
        require(V2.maxDeposit(address(this)) == 0 && V2.maxWithdraw(address(this)) == 0,
            "V2 assumptions changed; review integration");
    }
}
