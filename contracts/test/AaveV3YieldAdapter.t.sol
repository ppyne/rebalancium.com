// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {AaveV3YieldAdapter, IAaveV3Pool, IAaveAToken, AaveReserveData} from "../adapters/AaveV3YieldAdapter.sol";
import {BaseYieldAdapter} from "../adapters/BaseYieldAdapter.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {TestBase} from "./TestBase.sol";

interface MockIndex { function normalizedIncome() external view returns (uint256); }

/// @dev ERC20 storage is scaled units, externally reported balances use index.
contract MockAToken is ERC20 {
    address public immutable POOL;
    address public immutable UNDERLYING_ASSET_ADDRESS;
    constructor(address asset_) ERC20("Mock aUSDC","maUSDC") { POOL=msg.sender; UNDERLYING_ASSET_ADDRESS=asset_; }
    modifier onlyPool { require(msg.sender==POOL,"pool only"); _; }
    function decimals() public pure override returns(uint8){return 6;}
    function scaledBalanceOf(address user) external view returns(uint256){return super.balanceOf(user);}
    function scaledTotalSupply() external view returns(uint256){return super.totalSupply();}
    function balanceOf(address user) public view override returns(uint256){
        return Math.mulDiv(super.balanceOf(user),MockIndex(POOL).normalizedIncome(),1e27);
    }
    function totalSupply() public view override returns(uint256){
        return Math.mulDiv(super.totalSupply(),MockIndex(POOL).normalizedIncome(),1e27);
    }
    function mintScaled(address user,uint256 amount) external onlyPool {_mint(user,amount);}
    function burnScaled(address user,uint256 amount) external onlyPool {_burn(user,amount);}
    function release(address to,uint256 amount) external onlyPool {require(IERC20(UNDERLYING_ASSET_ADDRESS).transfer(to,amount));}
}
contract MockVariableDebt {
    uint256 public scaledTotalSupply;
    function setScaled(uint256 value) external {scaledTotalSupply=value;}
}
contract MockAavePool {
    IERC20 public immutable token;
    MockAToken public immutable atoken;
    MockVariableDebt public immutable variableDebt;
    AaveReserveData private reserve;
    uint256 public normalizedIncome=1e27;
    uint256 public normalizedDebt=1e27;
    uint128 public virtualBalance;
    mapping(address=>uint256) private config;
    bool public badReturn;
    bool public blockCollateral;
    bool public failQuote;

    constructor(IERC20 asset_) {
        token=asset_; atoken=new MockAToken(address(asset_)); variableDebt=new MockVariableDebt();
        reserve.aTokenAddress=address(atoken); reserve.variableDebtTokenAddress=address(variableDebt);
        reserve.id=4; reserve.liquidityIndex=1e27; reserve.variableBorrowIndex=1e27;
        flags(true,false,false,0);
    }
    function flags(bool active,bool frozen,bool paused,uint256 cap) public {
        reserve.configuration=(6<<48)|(cap<<116)|(active?1<<56:0)|(frozen?1<<57:0)|(paused?1<<60:0);
    }
    function indices(uint256 income,uint256 debt,uint128 treasury) external {
        normalizedIncome=income; normalizedDebt=debt; reserve.accruedToTreasury=treasury;
    }
    function setVirtual(uint128 amount) external {virtualBalance=amount;}
    function setFaults(bool wrongReturn,bool collateral,bool quote) external {
        badReturn=wrongReturn;blockCollateral=collateral;failQuote=quote;
    }
    function setDebt(address who) external {config[who]=1;}
    function changeAToken(address other) external {reserve.aTokenAddress=other;}
    function getReserveData(address) external view returns(AaveReserveData memory){require(!failQuote,"quote");return reserve;}
    function getReserveAToken(address) external view returns(address){return reserve.aTokenAddress;}
    function getReserveNormalizedIncome(address) external view returns(uint256){return normalizedIncome;}
    function getReserveNormalizedVariableDebt(address) external view returns(uint256){return normalizedDebt;}
    function getVirtualUnderlyingBalance(address) external view returns(uint128){return virtualBalance;}
    function getUserConfiguration(address who) external view returns(uint256){return config[who];}
    function setUserUseReserveAsCollateral(address,bool value) external {
        if(blockCollateral)return;
        if(value)config[msg.sender]|=1<<9; else config[msg.sender]&=~(uint256(1)<<9);
    }
    function supply(address asset,uint256 amount,address receiver,uint16) external {
        require(asset==address(token),"asset");
        require(token.transferFrom(msg.sender,address(atoken),amount));
        uint256 scaled=Math.mulDiv(amount,1e27,normalizedIncome);
        require(scaled!=0,"zero scaled");
        atoken.mintScaled(receiver,scaled);
        virtualBalance+=uint128(amount);
        config[receiver]|=1<<9;
    }
    function withdraw(address asset,uint256 amount,address receiver) external returns(uint256) {
        require(asset==address(token),"asset");
        require(amount<=virtualBalance,"virtual cash");
        uint256 scaled=Math.mulDiv(amount,1e27,normalizedIncome,Math.Rounding.Ceil);
        atoken.burnScaled(msg.sender,scaled);
        atoken.release(receiver,amount);
        virtualBalance-=uint128(amount);
        return badReturn?amount+1:amount;
    }
}

contract AaveV3YieldAdapterTest is TestBase {
    uint256 constant U=1e6;
    MockUSDC token;
    MockAavePool pool;
    MockAToken atoken;
    AaveV3YieldAdapter adapter;
    function setUp() public {
        token=new MockUSDC(6);pool=new MockAavePool(token);atoken=pool.atoken();
        adapter=new AaveV3YieldAdapter(token,address(this),IAaveV3Pool(address(pool)),IAaveAToken(address(atoken)));
        token.mint(address(this),10000*U);token.approve(address(adapter),type(uint256).max);
    }
    function testIdentityExactSupplyExitAndNoCollateral() public {
        eq(adapter.asset(),address(token));eq(adapter.vault(),address(this));
        eq(address(adapter.pool()),address(pool));eq(address(adapter.aToken()),address(atoken));
        adapter.deposit(100*U);
        eq(adapter.positionScaledBalance(),100*U);eq(adapter.totalAssets(),100*U);
        eq(pool.getUserConfiguration(address(adapter)),0);
        eq(token.allowance(address(adapter),address(pool)),0);
        adapter.withdraw(40*U);eq(adapter.totalAssets(),60*U);
        adapter.withdraw(60*U);eq(adapter.totalAssets(),0);eq(adapter.positionScaledBalance(),0);
    }
    function testIndexedBalanceReflectsInterest() public {
        adapter.deposit(100*U);pool.indices(1.1e27,1e27,0);
        eq(adapter.positionScaledBalance(),100*U);eq(adapter.totalAssets(),110*U);
        eq(adapter.maxWithdraw(),100*U);
        token.mint(address(atoken),10*U);pool.setVirtual(uint128(110*U));
        eq(adapter.maxWithdraw(),110*U);
        adapter.withdraw(10*U);require(adapter.totalAssets()<=100*U && adapter.totalAssets()>=100*U-2,"rounding");
    }
    function testCapIncludesTreasuryAndPendingBorrowInterest() public {
        adapter.deposit(100*U);
        pool.flags(true,false,false,1000);
        pool.indices(1.1e27,1.1e27,uint128(10*U));
        pool.variableDebt().setScaled(200*U);
        eq(adapter.maxDeposit(),859*U-2);
        pool.flags(true,false,false,140);
        eq(adapter.maxDeposit(),0);
        vm.expectRevert();adapter.deposit(U);
    }
    function testFrozenAllowsExitPausedAndInactiveDoNot() public {
        adapter.deposit(100*U);
        pool.flags(true,true,false,0);eq(adapter.maxDeposit(),0);eq(adapter.maxWithdraw(),100*U);
        adapter.withdraw(20*U);
        pool.flags(true,false,true,0);eq(adapter.maxDeposit(),0);eq(adapter.maxWithdraw(),0);
        token.mint(address(adapter),5*U);eq(adapter.maxWithdraw(),5*U);adapter.withdraw(5*U);
        pool.flags(false,false,false,0);eq(adapter.maxDeposit(),0);eq(adapter.maxWithdraw(),0);
        eq(adapter.totalAssets(),80*U);
    }
    function testActualAndVirtualLiquidityBothBound() public {
        adapter.deposit(100*U);pool.setVirtual(uint128(7*U));eq(adapter.maxWithdraw(),7*U);
        pool.setVirtual(uint128(100*U));token.burn(address(atoken),95*U);eq(adapter.maxWithdraw(),5*U);
        eq(adapter.totalAssets(),100*U); // illiquidity is not loss of the nominal claim
        vm.expectRevert();adapter.withdraw(6*U);
        adapter.withdraw(5*U);eq(adapter.totalAssets(),95*U);
    }
    function testRollbackForWrongReturnOrCollateral() public {
        pool.setFaults(false,true,false);uint256 before=token.balanceOf(address(this));
        vm.expectRevert(AaveV3YieldAdapter.DebtOrCollateral.selector);adapter.deposit(100*U);
        eq(token.balanceOf(address(this)),before);eq(adapter.totalAssets(),0);
        pool.setFaults(false,false,false);adapter.deposit(100*U);
        pool.setFaults(true,false,false);vm.expectRevert(BaseYieldAdapter.UnexpectedAssetDelta.selector);adapter.withdraw(10*U);
        eq(adapter.totalAssets(),100*U);
    }
    function testDebtAndUnavailableQuotesFailClosed() public {
        adapter.deposit(U);pool.setDebt(address(adapter));
        vm.expectRevert(AaveV3YieldAdapter.DebtOrCollateral.selector);adapter.totalAssets();
        vm.expectRevert(AaveV3YieldAdapter.DebtOrCollateral.selector);adapter.maxDeposit();
    }
    function testInvalidIdentityAndQuoteFault() public {
        MockAavePool other=new MockAavePool(token);
        address otherToken=address(other.atoken());
        vm.expectRevert(AaveV3YieldAdapter.InvalidReserve.selector);
        new AaveV3YieldAdapter(token,address(this),IAaveV3Pool(address(pool)),IAaveAToken(otherToken));
        pool.setFaults(false,false,true);vm.expectRevert();adapter.maxDeposit();
        vm.expectRevert();adapter.maxWithdraw();
        vm.expectRevert();adapter.totalAssets();
        pool.setFaults(false,false,false);pool.changeAToken(address(0xB0B));
        vm.expectRevert(AaveV3YieldAdapter.InvalidReserve.selector);adapter.maxDeposit();
    }
    function testUnauthorized() public {
        vm.prank(address(0xB0B));vm.expectRevert(BaseYieldAdapter.Unauthorized.selector);adapter.deposit(U);
        vm.prank(address(0xB0B));vm.expectRevert(BaseYieldAdapter.Unauthorized.selector);adapter.withdraw(U);
    }
    function testFuzzConservativeLiquidity(uint256 x,uint256 y) public {
        uint256 amount=(x%1000+1)*U;adapter.deposit(amount);
        uint256 available=y%(amount+1);pool.setVirtual(uint128(available));
        eq(adapter.maxWithdraw(),available);eq(adapter.totalAssets(),amount);
        if(available!=0){adapter.withdraw(available);eq(adapter.totalAssets(),amount-available);}
    }
    function testFuzzCapAfterAccrual(uint256 x,uint256 y) public {
        adapter.deposit(100*U);uint256 cap=(x%1000+1);uint256 treasury=y%100*U;
        pool.flags(true,false,false,cap);pool.indices(1e27,1.1e27,uint128(treasury));
        pool.variableDebt().setScaled(200*U);
        uint256 used=120*U+treasury;
        eq(adapter.maxDeposit(),cap*U>used+2?cap*U-used-2:0);
    }
}
