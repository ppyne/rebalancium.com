// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {CompoundV3YieldAdapter, ICompoundV3Comet} from "../adapters/CompoundV3YieldAdapter.sol";
import {MorphoV2YieldAdapter, IMorphoVaultV2} from "../adapters/MorphoV2YieldAdapter.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {SparkForkBase} from "./SparkFork.t.sol";

abstract contract CompoundForkBase is SparkForkBase {
    ICompoundV3Comet internal constant COMET = ICompoundV3Comet(0xb125E6687d4313864e53df431d5425969c15Eb2F);
    CompoundV3YieldAdapter internal compound;
    function setupCompound() internal {
        setupSpark();
        require(COMET.baseToken() == address(USDC) && COMET.decimals() == 6, "Comet identity changed");
        compound = new CompoundV3YieldAdapter(USDC, address(manager), COMET);
    }
    function compoundNAV() internal view returns (uint256) {
        require(COMET.borrowBalanceOf(address(compound)) == 0, "Comet debt");
        (int104 p,,,,) = COMET.userBasic(address(compound));
        require(p >= 0, "negative principal");
        return COMET.balanceOf(address(compound)) + USDC.balanceOf(address(compound));
    }
}

contract CompoundV3ForkTest is CompoundForkBase {
    function setUp() public {
        setupCompound();
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](1);
        p[0] = TreasuryManager.Allocation(compound, 9000, 100 * U);
        vault.configureTreasury(p, 1000);
        fund();
        require(compound.maxDeposit() >= 50 * U, "Comet capacity");
        vault.adjustTreasuryPosition(0, 50 * U, true, 2);
        require(compound.positionPrincipal() > 0 && compound.totalAssets() == compoundNAV(), "Comet NAV");
        require(USDC.allowance(address(compound), address(COMET)) == 0, "allowance");
        require(compound.maxWithdraw() >= 10 * U, "Comet liquidity");
        vault.adjustTreasuryPosition(0, 10 * U, false, 2);
        vault.recoverTreasuryIdle(10 * U);
        uint256 beforeExit = vault.totalAssets();
        vault.withdraw(10 * U, address(this), address(this));
        require(vault.totalAssets() == beforeExit - 10 * U, "exit NAV");
    }
    function testCompoundSupplyExitAndSevenDayAccrual() public {
        uint256 beforeNAV = vault.totalAssets();
        uint256 principal = compound.positionPrincipal();
        uint256 supply = vault.totalSupply();
        vm.warp(block.timestamp + 7 days);
        uint256 afterNAV = vault.totalAssets();
        require(afterNAV > beforeNAV, "no accrual");
        require(compound.positionPrincipal() == principal && vault.totalSupply() == supply, "principal/share changed");
        require(afterNAV == USDC.balanceOf(address(vault)) + USDC.balanceOf(address(manager)) + compoundNAV(), "aggregate NAV");
        emit log_named_uint("Compound NAV before seven-day local warp (raw USDC)", beforeNAV);
        emit log_named_uint("Compound NAV after seven-day local warp (raw USDC)", afterNAV);
        vault.adjustTreasuryPosition(0, 5 * U, false, 2);
        vault.recoverTreasuryIdle(5 * U);
        uint256 beforeExit = vault.totalAssets();
        vault.withdraw(5 * U, address(this), address(this));
        require(vault.totalAssets() == beforeExit - 5 * U, "accrued exit NAV");
        require(COMET.borrowBalanceOf(address(compound)) == 0, "debt after exit");
    }
}

contract CompoundSparkAaveMorphoCombinedForkTest is CompoundForkBase {
    MorphoV2YieldAdapter internal morpho;
    IMorphoVaultV2 internal constant PRIME = IMorphoVaultV2(0xbeef0e0834849aCC03f0089F01f4F1Eeb06873C9);
    function setUp() public {
        setupCompound();
        morpho = new MorphoV2YieldAdapter(USDC, address(manager), PRIME, 0xfDd31Cdf6712c47A4e67037D9F2E35587f5404C0);
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](4);
        p[0] = TreasuryManager.Allocation(compound, 2250, 100 * U);
        p[1] = TreasuryManager.Allocation(spark, 2250, 100 * U);
        p[2] = TreasuryManager.Allocation(adapter, 2250, 100 * U);
        p[3] = TreasuryManager.Allocation(morpho, 2250, 100 * U);
        vault.configureTreasury(p, 1000);
        fund();
        for (uint256 i; i < 4; ++i) vault.adjustTreasuryPosition(i, 22 * U, true, 2);
    }
    function testFourProtocolAccrualAndExit() public {
        uint256 beforeNAV = vault.totalAssets();
        uint256 principal = compound.positionPrincipal();
        uint256 sparkShares = spark.positionShares();
        uint256 scaled = adapter.positionScaledBalance();
        uint256 morphoShares = morpho.positionShares();
        uint256 supply = vault.totalSupply();
        require(principal > 0 && sparkShares > 0 && scaled > 0 && morphoShares > 0, "missing position");
        vm.warp(block.timestamp + 7 days);
        uint256 afterNAV = vault.totalAssets();
        require(afterNAV > beforeNAV, "no accrual");
        require(compound.positionPrincipal() == principal && spark.positionShares() == sparkShares &&
            adapter.positionScaledBalance() == scaled && morpho.positionShares() == morphoShares &&
            vault.totalSupply() == supply, "principal/share changed");
        require(afterNAV == USDC.balanceOf(address(vault)) + USDC.balanceOf(address(manager)) +
            compoundNAV() + sparkNAV() + ATOKEN.balanceOf(address(adapter)) +
            PRIME.convertToAssets(morphoShares), "combined NAV");
        emit log_named_uint("Four-protocol NAV before warp (raw USDC)", beforeNAV);
        emit log_named_uint("Four-protocol NAV after warp (raw USDC)", afterNAV);
        for (uint256 i; i < 4; ++i) vault.adjustTreasuryPosition(i, 5 * U, false, 2);
        vault.recoverTreasuryIdle(20 * U);
        uint256 beforeExit = vault.totalAssets();
        vault.withdraw(20 * U, address(this), address(this));
        require(vault.totalAssets() == beforeExit - 20 * U, "combined exit NAV");
        require(COMET.borrowBalanceOf(address(compound)) == 0, "debt after exit");
    }
}
