// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;
import {SparkYieldAdapter, ISparkUSDCVault} from "../adapters/SparkYieldAdapter.sol";
import {MorphoV2YieldAdapter, IMorphoVaultV2} from "../adapters/MorphoV2YieldAdapter.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {AaveV3ForkBase} from "./AaveV3Fork.t.sol";

interface ISparkIdentity {
    function psm() external view returns (address);
    function rateProvider() external view returns (address);
}

abstract contract SparkForkBase is AaveV3ForkBase {
    ISparkUSDCVault internal constant SUSDC = ISparkUSDCVault(0x3128a0F7f0ea68E7B7c9B00AFa7E41045828e858);
    SparkYieldAdapter internal spark;
    function setupSpark() internal {
        setupVault();
        require(SUSDC.asset() == address(USDC) && SUSDC.decimals() == 18, "Spark asset changed");
        require(ISparkIdentity(address(SUSDC)).psm() == 0x1601843c5E9bC251A3272907010AFa41Fa18347E, "PSM changed");
        require(ISparkIdentity(address(SUSDC)).rateProvider() == 0x65d946e533748A998B1f0E430803e39A6388f7a1, "rate provider changed");
        spark = new SparkYieldAdapter(USDC, address(manager), SUSDC);
    }
    function sparkNAV() internal view returns (uint256) {
        return SUSDC.convertToAssets(SUSDC.balanceOf(address(spark))) + USDC.balanceOf(address(spark));
    }
}

contract SparkForkTest is SparkForkBase {
    function setUp() public {
        setupSpark();
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](1);
        p[0] = TreasuryManager.Allocation(spark, 9000, 100 * U);
        vault.configureTreasury(p, 1000);
        fund();
        require(spark.maxDeposit() >= 50 * U, "Spark capacity");
        vault.adjustTreasuryPosition(0, 50 * U, true, 2);
        require(spark.positionShares() > 0 && spark.totalAssets() == sparkNAV(), "Spark NAV");
        require(USDC.allowance(address(spark), address(SUSDC)) == 0, "allowance");
        require(spark.maxWithdraw() >= 10 * U, "Spark liquidity");
        vault.adjustTreasuryPosition(0, 10 * U, false, 2);
        vault.recoverTreasuryIdle(10 * U);
        uint256 beforeExit = vault.totalAssets();
        vault.withdraw(10 * U, address(this), address(this));
        require(vault.totalAssets() == beforeExit - 10 * U, "exit NAV");
    }
    function testSparkDepositExitAndSevenDayAccrual() public {
        uint256 beforeNAV = vault.totalAssets();
        uint256 shares = spark.positionShares();
        uint256 supply = vault.totalSupply();
        vm.warp(block.timestamp + 7 days);
        uint256 afterNAV = vault.totalAssets();
        require(afterNAV > beforeNAV, "no accrual");
        require(spark.positionShares() == shares && vault.totalSupply() == supply, "share count changed");
        require(afterNAV == USDC.balanceOf(address(vault)) + USDC.balanceOf(address(manager)) + sparkNAV(), "aggregate NAV");
        emit log_named_uint("Spark NAV before seven-day local warp (raw USDC)", beforeNAV);
        emit log_named_uint("Spark NAV after seven-day local warp (raw USDC)", afterNAV);
        vault.adjustTreasuryPosition(0, 5 * U, false, 2);
        vault.recoverTreasuryIdle(5 * U);
        uint256 beforeExit = vault.totalAssets();
        vault.withdraw(5 * U, address(this), address(this));
        require(vault.totalAssets() == beforeExit - 5 * U, "accrued exit NAV");
    }
}

contract SparkAaveMorphoCombinedForkTest is SparkForkBase {
    MorphoV2YieldAdapter internal morpho;
    IMorphoVaultV2 internal constant PRIME = IMorphoVaultV2(0xbeef0e0834849aCC03f0089F01f4F1Eeb06873C9);
    function setUp() public {
        setupSpark();
        morpho = new MorphoV2YieldAdapter(USDC, address(manager), PRIME, 0xfDd31Cdf6712c47A4e67037D9F2E35587f5404C0);
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](3);
        p[0] = TreasuryManager.Allocation(spark, 3000, 100 * U);
        p[1] = TreasuryManager.Allocation(adapter, 3000, 100 * U);
        p[2] = TreasuryManager.Allocation(morpho, 3000, 100 * U);
        vault.configureTreasury(p, 1000);
        fund();
        for (uint256 i; i < 3; ++i) vault.adjustTreasuryPosition(i, 29 * U, true, 2);
    }
    function testThreeProtocolAccrualAndExit() public {
        uint256 beforeNAV = vault.totalAssets();
        uint256 sparkShares = spark.positionShares();
        uint256 scaled = adapter.positionScaledBalance();
        uint256 morphoShares = morpho.positionShares();
        uint256 supply = vault.totalSupply();
        require(sparkShares > 0 && scaled > 0 && morphoShares > 0, "missing position");
        vm.warp(block.timestamp + 7 days);
        uint256 afterNAV = vault.totalAssets();
        require(afterNAV > beforeNAV, "no accrual");
        require(spark.positionShares() == sparkShares && adapter.positionScaledBalance() == scaled &&
            morpho.positionShares() == morphoShares && vault.totalSupply() == supply, "share count changed");
        require(afterNAV == USDC.balanceOf(address(vault)) + USDC.balanceOf(address(manager)) +
            sparkNAV() + ATOKEN.balanceOf(address(adapter)) + PRIME.convertToAssets(morphoShares), "combined NAV");
        emit log_named_uint("Three-protocol NAV before warp (raw USDC)", beforeNAV);
        emit log_named_uint("Three-protocol NAV after warp (raw USDC)", afterNAV);
        for (uint256 i; i < 3; ++i) vault.adjustTreasuryPosition(i, 5 * U, false, 2);
        vault.recoverTreasuryIdle(15 * U);
        uint256 beforeExit = vault.totalAssets();
        vault.withdraw(15 * U, address(this), address(this));
        require(vault.totalAssets() == beforeExit - 15 * U, "combined exit NAV");
    }
}
