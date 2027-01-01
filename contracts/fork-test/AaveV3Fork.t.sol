// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {AaveV3YieldAdapter, IAaveV3Pool, IAaveAToken} from "../adapters/AaveV3YieldAdapter.sol";
import {MorphoV2YieldAdapter, IMorphoVaultV2} from "../adapters/MorphoV2YieldAdapter.sol";
import {ManagedRUSDCVault} from "../ManagedRUSDCVault.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {ForkVm} from "./MorphoV1Fork.t.sol";

/// @dev Read-only RPC, synthetic locally credited USDC, no real transactions.
abstract contract AaveV3ForkBase {
    ForkVm internal constant vm = ForkVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    IERC20 internal constant USDC = IERC20(0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913);
    IAaveV3Pool internal constant POOL = IAaveV3Pool(0xA238Dd80C259a72e81d7e4664a9801593F98d1c5);
    IAaveAToken internal constant ATOKEN = IAaveAToken(0x4e65fE4DbA92790696d040ac24Aa414708F5c0AB);
    uint256 internal constant U = 1e6;
    ManagedRUSDCVault internal vault;
    TreasuryManager internal manager;
    AaveV3YieldAdapter internal adapter;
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

    function setupVault() internal {
        require(block.chainid == 8453, "run only on Base fork");
        require(POOL.getReserveAToken(address(USDC)) == address(ATOKEN), "Aave reserve changed");
        creditLocalUSDC(100 * U);
        vault = new ManagedRUSDCVault(USDC, address(this));
        manager = new TreasuryManager(USDC, address(vault));
        vault.bindTreasury(manager);
        adapter = new AaveV3YieldAdapter(USDC, address(manager), POOL, ATOKEN);
    }
    function fund() internal {
        require(USDC.approve(address(vault), 100 * U));
        vault.deposit(100 * U, address(this));
        vault.fundTreasury(100 * U);
    }
}

contract AaveV3ForkTest is AaveV3ForkBase {
    function setUp() public {
        setupVault();
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](1);
        p[0] = TreasuryManager.Allocation(adapter, 9000, 100 * U);
        vault.configureTreasury(p, 1000);
        fund();
        require(adapter.maxDeposit() >= 50 * U, "Aave capacity");
        vault.adjustTreasuryPosition(0, 50 * U, true, 2);
        require(adapter.positionScaledBalance() > 0, "no aTokens");
        require(POOL.getUserConfiguration(address(adapter)) == 0, "collateral/debt enabled");
        require(adapter.totalAssets() == ATOKEN.balanceOf(address(adapter)), "aToken NAV mismatch");
        require(USDC.allowance(address(adapter), address(POOL)) == 0, "persistent allowance");
        require(adapter.maxWithdraw() >= 10 * U, "Aave liquidity");
        vault.adjustTreasuryPosition(0, 10 * U, false, 2);
        vault.recoverTreasuryIdle(10 * U);
        uint256 beforeExit = vault.totalAssets();
        vault.withdraw(10 * U, address(this), address(this));
        require(vault.totalAssets() == beforeExit - 10 * U, "exit NAV");
    }

    function testAaveSupplyExitAndSevenDayAccrual() public {
        uint256 beforeNAV = vault.totalAssets();
        uint256 beforeScaled = adapter.positionScaledBalance();
        uint256 beforeNominal = ATOKEN.balanceOf(address(adapter));
        uint256 beforeSupply = vault.totalSupply();
        vm.warp(block.timestamp + 7 days);
        uint256 afterNAV = vault.totalAssets();
        require(afterNAV > beforeNAV && ATOKEN.balanceOf(address(adapter)) > beforeNominal, "no accrual");
        require(adapter.positionScaledBalance() == beforeScaled && vault.totalSupply() == beforeSupply, "scaled/share count changed");
        require(afterNAV == USDC.balanceOf(address(vault)) + USDC.balanceOf(address(manager))
            + ATOKEN.balanceOf(address(adapter)), "NAV mismatch");
        emit log_named_uint("Aave NAV before seven-day local warp (raw USDC)", beforeNAV);
        emit log_named_uint("Aave NAV after seven-day local warp (raw USDC)", afterNAV);
        vault.adjustTreasuryPosition(0, 5 * U, false, 2);
        vault.recoverTreasuryIdle(5 * U);
        uint256 beforeExit = vault.totalAssets();
        vault.withdraw(5 * U, address(this), address(this));
        require(vault.totalAssets() == beforeExit - 5 * U, "accrued exit NAV");
    }
}

contract AaveMorphoCombinedForkTest is AaveV3ForkBase {
    MorphoV2YieldAdapter internal morpho;
    IMorphoVaultV2 internal constant PRIME = IMorphoVaultV2(0xbeef0e0834849aCC03f0089F01f4F1Eeb06873C9);

    function setUp() public {
        setupVault();
        morpho = new MorphoV2YieldAdapter(USDC, address(manager), PRIME, 0xfDd31Cdf6712c47A4e67037D9F2E35587f5404C0);
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](2);
        p[0] = TreasuryManager.Allocation(adapter, 4500, 100 * U);
        p[1] = TreasuryManager.Allocation(morpho, 4500, 100 * U);
        vault.configureTreasury(p, 1000);
        fund();
        vault.adjustTreasuryPosition(0, 40 * U, true, 2);
        vault.adjustTreasuryPosition(1, 40 * U, true, 2);
    }

    function testCombinedAccrualAndExit() public {
        require(PRIME.firstTotalAssets() == 0, "Morpho transient accrual");
        uint256 beforeNAV = vault.totalAssets();
        uint256 scaled = adapter.positionScaledBalance();
        uint256 shares = morpho.positionShares();
        uint256 supply = vault.totalSupply();
        require(scaled > 0 && shares > 0, "missing external positions");
        vm.warp(block.timestamp + 7 days);
        uint256 afterNAV = vault.totalAssets();
        require(afterNAV > beforeNAV, "no accrual");
        require(adapter.positionScaledBalance() == scaled && morpho.positionShares() == shares &&
            vault.totalSupply() == supply, "share count changed");
        require(afterNAV == USDC.balanceOf(address(vault)) + USDC.balanceOf(address(manager)) +
            ATOKEN.balanceOf(address(adapter)) + PRIME.convertToAssets(shares), "combined NAV");
        emit log_named_uint("Combined Aave/Morpho NAV before warp (raw USDC)", beforeNAV);
        emit log_named_uint("Combined Aave/Morpho NAV after warp (raw USDC)", afterNAV);
        vault.adjustTreasuryPosition(0, 5 * U, false, 2);
        vault.adjustTreasuryPosition(1, 5 * U, false, 2);
        vault.recoverTreasuryIdle(10 * U);
        uint256 beforeExit = vault.totalAssets();
        vault.withdraw(10 * U, address(this), address(this));
        require(vault.totalAssets() == beforeExit - 10 * U, "combined exit NAV");
    }
}
