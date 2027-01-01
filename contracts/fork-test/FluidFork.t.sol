// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;
import {FluidYieldAdapter, IFluidLendingToken, IFluidLiquidityView} from "../adapters/FluidYieldAdapter.sol";
import {MorphoV2YieldAdapter, IMorphoVaultV2} from "../adapters/MorphoV2YieldAdapter.sol";
import {TreasuryObservatory} from "../observatory/TreasuryObservatory.sol";
import {TreasuryManager} from "../treasury/TreasuryManager.sol";
import {CompoundForkBase} from "./CompoundV3Fork.t.sol";

abstract contract FluidForkBase is CompoundForkBase {
    IFluidLendingToken internal constant FUSDC = IFluidLendingToken(0xf42f5795D9ac7e9D757dB633D693cD548Cfd9169);
    IFluidLiquidityView internal constant LIQUIDITY = IFluidLiquidityView(0x52Aa899454998Be5b000Ad077a46Bbe360F4e497);
    FluidYieldAdapter internal fluid;
    function setupFluid() internal {
        setupCompound();
        require(FUSDC.asset() == address(USDC) && FUSDC.decimals() == 6, "Fluid identity");
        require(FUSDC.getData().liquidity == address(LIQUIDITY), "Liquidity changed");
        fluid = new FluidYieldAdapter(USDC, address(manager), FUSDC, LIQUIDITY);
    }
    function fluidNAV() internal view returns (uint256) {
        return FUSDC.convertToAssets(FUSDC.balanceOf(address(fluid))) + USDC.balanceOf(address(fluid));
    }
}

contract FluidForkTest is FluidForkBase {
    function setUp() public {
        setupFluid();
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](1);
        p[0] = TreasuryManager.Allocation(fluid, 9000, 100 * U);
        vault.configureTreasury(p, 1000);
        fund();
        require(fluid.maxDeposit() >= 50 * U && fluid.minimumDeposit() <= 50 * U, "Fluid capacity");
        vault.adjustTreasuryPosition(0, 50 * U, true, 2);
        require(fluid.positionShares() > 0 && fluid.totalAssets() == fluidNAV(), "Fluid NAV");
        require(USDC.allowance(address(fluid), address(FUSDC)) == 0, "allowance");
        require(fluid.maxWithdraw() >= 10 * U, "Fluid liquidity");
        vault.adjustTreasuryPosition(0, 10 * U, false, 2);
        vault.recoverTreasuryIdle(10 * U);
        uint256 beforeExit = vault.totalAssets();
        vault.withdraw(10 * U, address(this), address(this));
        require(vault.totalAssets() == beforeExit - 10 * U, "exit NAV");
    }
    function testFluidDepositExitAndSevenDayAccrual() public {
        uint256 beforeNAV = vault.totalAssets();
        uint256 shares = fluid.positionShares();
        uint256 supply = vault.totalSupply();
        vm.warp(block.timestamp + 7 days);
        uint256 afterNAV = vault.totalAssets();
        require(afterNAV > beforeNAV, "no accrual");
        require(fluid.positionShares() == shares && vault.totalSupply() == supply, "share count changed");
        require(afterNAV == USDC.balanceOf(address(vault)) + USDC.balanceOf(address(manager)) + fluidNAV(), "aggregate NAV");
        emit log_named_uint("Fluid NAV before seven-day local warp (raw USDC)", beforeNAV);
        emit log_named_uint("Fluid NAV after seven-day local warp (raw USDC)", afterNAV);
        vault.adjustTreasuryPosition(0, 5 * U, false, 2);
        vault.recoverTreasuryIdle(5 * U);
        uint256 beforeExit = vault.totalAssets();
        vault.withdraw(5 * U, address(this), address(this));
        require(vault.totalAssets() == beforeExit - 5 * U, "accrued exit NAV");
    }
}

contract FiveProtocolCombinedForkTest is FluidForkBase {
    MorphoV2YieldAdapter internal morpho;
    IMorphoVaultV2 internal constant PRIME = IMorphoVaultV2(0xbeef0e0834849aCC03f0089F01f4F1Eeb06873C9);
    function setUp() public {
        setupFluid();
        morpho = new MorphoV2YieldAdapter(USDC, address(manager), PRIME, 0xfDd31Cdf6712c47A4e67037D9F2E35587f5404C0);
        TreasuryManager.Allocation[] memory p = new TreasuryManager.Allocation[](5);
        p[0] = TreasuryManager.Allocation(fluid, 1800, 100 * U);
        p[1] = TreasuryManager.Allocation(compound, 1800, 100 * U);
        p[2] = TreasuryManager.Allocation(spark, 1800, 100 * U);
        p[3] = TreasuryManager.Allocation(adapter, 1800, 100 * U);
        p[4] = TreasuryManager.Allocation(morpho, 1800, 100 * U);
        vault.configureTreasury(p, 1000);
        fund();
        for (uint256 i; i < 5; ++i) vault.adjustTreasuryPosition(i, 17 * U, true, 2);
    }
    function testFiveProtocolAccrualAndExit() public {
        uint256 beforeNAV = vault.totalAssets();
        uint256 fluidShares = fluid.positionShares();
        uint256 principal = compound.positionPrincipal();
        uint256 sparkShares = spark.positionShares();
        uint256 scaled = adapter.positionScaledBalance();
        uint256 morphoShares = morpho.positionShares();
        uint256 supply = vault.totalSupply();
        require(fluidShares > 0 && principal > 0 && sparkShares > 0 && scaled > 0 && morphoShares > 0, "missing position");
        vm.warp(block.timestamp + 7 days);
        uint256 afterNAV = vault.totalAssets();
        require(afterNAV > beforeNAV, "no accrual");
        require(fluid.positionShares() == fluidShares && compound.positionPrincipal() == principal &&
            spark.positionShares() == sparkShares && adapter.positionScaledBalance() == scaled &&
            morpho.positionShares() == morphoShares && vault.totalSupply() == supply, "share/principal changed");
        require(afterNAV == USDC.balanceOf(address(vault)) + USDC.balanceOf(address(manager)) +
            fluidNAV() + compoundNAV() + sparkNAV() + ATOKEN.balanceOf(address(adapter)) +
            PRIME.convertToAssets(morphoShares), "combined NAV");
        verifyObservation();
        emit log_named_uint("Five-protocol NAV before warp (raw USDC)", beforeNAV);
        emit log_named_uint("Five-protocol NAV after warp (raw USDC)", afterNAV);
        for (uint256 i; i < 5; ++i) vault.adjustTreasuryPosition(i, 5 * U, false, 2);
        vault.recoverTreasuryIdle(25 * U);
        uint256 beforeExit = vault.totalAssets();
        vault.withdraw(25 * U, address(this), address(this));
        require(vault.totalAssets() == beforeExit - 25 * U, "combined exit NAV");
        require(COMET.borrowBalanceOf(address(compound)) == 0, "debt after exit");
    }
    function verifyObservation() internal {
        TreasuryObservatory observer = new TreasuryObservatory(vault);
        (TreasuryObservatory.Overview memory o, TreasuryObservatory.Position[] memory rows) = observer.observe();
        require(o.status == 31 && rows.length == 5, "observation incomplete");
        require(o.vaultNAV == vault.totalAssets() && o.availableLiquidity == vault.availableLiquidity(), "canonical quotes");
        uint256 nav = o.vaultIdle + o.managerIdle;
        uint256 liquid = nav;
        for (uint256 i; i < rows.length; ++i) {
            require(rows[i].status == 1023 && rows[i].hasPosition && rows[i].externalUnits > 0, "position observation");
            require(rows[i].supplied == 17 * U && rows[i].recalled == 0, "flow history");
            nav += rows[i].nav;
            liquid += rows[i].automaticLiquidity;
        }
        require(nav == o.vaultNAV && liquid == o.availableLiquidity, "observation totals");
    }

}
