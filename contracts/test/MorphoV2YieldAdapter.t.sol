// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {ERC4626} from "@openzeppelin/contracts/token/ERC20/extensions/ERC4626.sol";
import {MorphoV2YieldAdapter, IMorphoVaultV2, MorphoMarketParams} from "../adapters/MorphoV2YieldAdapter.sol";
import {BaseYieldAdapter} from "../adapters/BaseYieldAdapter.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {TestBase} from "./TestBase.sol";

contract MockBlue {
    uint128 public supply = 1000e6;
    uint128 public borrow = 500e6;
    function setBalances(uint128 s, uint128 b) external { supply = s; borrow = b; }
    function market(bytes32) external view returns (uint128,uint128,uint128,uint128,uint128,uint128) {
        return (supply, 1e15, borrow, 1e15, 1, 0);
    }
}
contract MockV2Route {
    address public immutable parentVault;
    address public immutable asset;
    address public immutable morpho;
    address public immutable adaptiveCurveIrm;
    bytes32 public immutable adapterId = keccak256("test adapter");
    uint256 public expected;
    bool public badIds;
    constructor(address v, address a, address b, address i) { parentVault=v; asset=a; morpho=b; adaptiveCurveIrm=i; }
    function expectedSupplyAssets(bytes32) external view returns (uint256) { return expected; }
    function setExpected(uint256 e) external { expected=e; }
    function setBadIds(bool value) external { badIds=value; }
    function ids(MorphoMarketParams memory p) public view returns (bytes32[] memory a) {
        a=new bytes32[](3);
        a[0]=adapterId;
        a[1]=badIds ? adapterId : keccak256(abi.encode("collateralToken",p.collateralToken));
        a[2]=keccak256(abi.encode("this/marketParams",address(this),p));
    }
}

/// @dev Local V2-like ERC4626: max views intentionally zero, custom gates and cap views.
/// Execution uses actual integer share math and hooks. Market balances are
/// synthetic quote fixtures, not a simulator of Blue lending.
contract MockVaultV2 is ERC4626 {
    address public liquidityAdapter;
    bytes public liquidityData;
    uint256 public firstTotalAssets;
    mapping(bytes32=>uint256) public allocation;
    mapping(bytes32=>uint256) public absoluteCap;
    mapping(bytes32=>uint256) public relativeCap;
    bool public receiveShares = true;
    bool public sendShares = true;
    bool public receiveAssets = true;
    bool public sendAssets = true;
    bool public registered = true;
    bool public failQuote;
    uint256 public reportedExtra;
    constructor(IERC20 a) ERC20("Mock V2","mv2") ERC4626(a) {}
    function route(address a, bytes memory d) external { liquidityAdapter=a; liquidityData=d; }
    function setFirst(uint256 a) external { firstTotalAssets=a; }
    function setCap(bytes32 id, uint256 alloc, uint256 abs, uint256 rel) external {
        allocation[id]=alloc; absoluteCap[id]=abs; relativeCap[id]=rel;
    }
    function setGates(bool rs, bool ss, bool ra, bool sa) external {
        receiveShares=rs; sendShares=ss; receiveAssets=ra; sendAssets=sa;
    }
    function setRegistered(bool b) external { registered=b; }
    function setFailQuote(bool b) external { failQuote=b; }
    function setExtra(uint256 a) external { reportedExtra=a; }
    function moveCash(address to,uint256 amount) external { require(IERC20(asset()).transfer(to,amount)); }
    function isAdapter(address) external view returns (bool) { return registered; }
    function canReceiveShares(address) external view returns (bool) { return receiveShares; }
    function canSendShares(address) external view returns (bool) { return sendShares; }
    function canReceiveAssets(address) external view returns (bool) { return receiveAssets; }
    function canSendAssets(address) external view returns (bool) { return sendAssets; }
    function totalAssets() public view override returns (uint256) { require(!failQuote,"fault"); return super.totalAssets()+reportedExtra; }
    function maxDeposit(address) public pure override returns (uint256) { return 0; }
    function maxMint(address) public pure override returns (uint256) { return 0; }
    function maxWithdraw(address) public pure override returns (uint256) { return 0; }
    function maxRedeem(address) public pure override returns (uint256) { return 0; }
    function deposit(uint256 assets,address receiver) public override returns(uint256 shares) {
        require(receiveShares && sendAssets,"gated"); shares=previewDeposit(assets); _deposit(msg.sender,receiver,assets,shares);
    }
    function withdraw(uint256 assets,address receiver,address owner) public override returns(uint256 shares) {
        require(sendShares && receiveAssets,"gated"); shares=previewWithdraw(assets); _withdraw(msg.sender,receiver,owner,assets,shares);
    }
}

contract MorphoV2YieldAdapterTest is TestBase {
    uint256 constant U=1e6;
    MockUSDC token;
    MockVaultV2 externalVault;
    MockBlue blue;
    MockV2Route route;
    MorphoV2YieldAdapter adapter;
    MorphoMarketParams params;
    bytes32[] ids;
    function setUp() public {
        token=new MockUSDC(6);
        externalVault=new MockVaultV2(token);
        blue=new MockBlue();
        route=new MockV2Route(address(externalVault),address(token),address(blue),address(this));
        params=MorphoMarketParams(address(token),address(0xCA11),address(0x0A),address(this),0.8e18);
        externalVault.route(address(route),abi.encode(params));
        ids=route.ids(params);
        for(uint256 i;i<3;++i) externalVault.setCap(ids[i],100*U,500*U,1e18);
        route.setExpected(100*U);
        token.mint(address(blue),500*U);
        token.mint(address(this),1000*U);
        // Seed external shares at existing NAV before depositing from adapter.
        token.approve(address(externalVault),100*U);
        externalVault.deposit(100*U,address(this));
        token.mint(address(externalVault),1000*U);
        adapter=new MorphoV2YieldAdapter(token,address(this),IMorphoVaultV2(address(externalVault)),address(route));
        token.approve(address(adapter),type(uint256).max);
    }
    function testCapacityUsesAllCapsAndAccruedGrowth() public {
        eq(externalVault.maxDeposit(address(adapter)),0);
        eq(adapter.maxDeposit(),400*U-2);
        route.setExpected(120*U);
        eq(adapter.maxDeposit(),380*U-2);
        externalVault.setCap(ids[1],100*U,130*U,1e18);
        eq(adapter.maxDeposit(),10*U-2);
        externalVault.setCap(ids[1],100*U,120*U,1e18);
        eq(adapter.maxDeposit(),0);
    }
    function testRelativeCapUsesFirstNAVAndDoesNotCreditLoss() public {
        externalVault.setFirst(1000*U);
        externalVault.setCap(ids[0],100*U,500*U,0.2e18);
        route.setExpected(90*U);
        eq(adapter.maxDeposit(),100*U-2);
        route.setExpected(110*U);
        eq(adapter.maxDeposit(),90*U-2);
    }
    function testGatesAndUnrecognizedRouteFailClosed() public {
        externalVault.setGates(false,true,true,true); eq(adapter.maxDeposit(),0);
        externalVault.setGates(true,true,true,false); eq(adapter.maxDeposit(),0);
        externalVault.setGates(true,true,true,true);
        externalVault.setRegistered(false); eq(adapter.maxDeposit(),0);
        externalVault.setRegistered(true);
        route.setBadIds(true); eq(adapter.maxDeposit(),0);
        route.setBadIds(false);
        externalVault.route(address(0xB0B),abi.encode(params)); eq(adapter.maxDeposit(),0);
        externalVault.route(address(route),hex"11"); eq(adapter.maxDeposit(),0);
    }
    function testShareExecutionWithoutStandardMaxAndIdleExit() public {
        adapter.deposit(100*U);
        require(adapter.positionShares()>0,"no shares");
        eq(adapter.totalAssets(),externalVault.convertToAssets(adapter.positionShares()));
        eq(token.allowance(address(adapter),address(externalVault)),0);
        require(adapter.maxWithdraw()>=20*U,"idle quote");
        uint256 beforeBalance=token.balanceOf(address(this));
        adapter.withdraw(20*U); eq(token.balanceOf(address(this)),beforeBalance+20*U);
        externalVault.setGates(true,false,true,true);
        eq(adapter.maxWithdraw(),0);
        token.mint(address(adapter),U); eq(adapter.maxWithdraw(),U);
        adapter.withdraw(U); eq(token.balanceOf(address(adapter)),0);
    }
    function testMarketLiquidityCappedByPositionAndAvailableCash() public {
        adapter.deposit(100*U);
        uint256 cash=token.balanceOf(address(externalVault));
        externalVault.moveCash(address(blue),cash-5*U);
        externalVault.setExtra(cash-5*U);
        uint256 claim=adapter.totalAssets();
        require(claim>30*U,"claim too low");
        blue.setBalances(uint128(1000*U),uint128(980*U));
        route.setExpected(50*U);
        eq(adapter.maxWithdraw(),25*U);
        route.setExpected(10*U); eq(adapter.maxWithdraw(),15*U);
        externalVault.route(address(0xB0B),abi.encode(params)); eq(adapter.maxWithdraw(),5*U);
        eq(adapter.totalAssets(),claim);
    }
    function testIdleOnlyRouteAndQuoteFailure() public {
        externalVault.route(address(0),"");
        MorphoV2YieldAdapter idle=new MorphoV2YieldAdapter(token,address(this),IMorphoVaultV2(address(externalVault)),address(0));
        require(idle.maxDeposit()>100*U,"idle deposit unavailable");
        token.approve(address(idle),U); idle.deposit(U);
        require(idle.positionShares()>0,"no shares");
        externalVault.setFailQuote(true);
        vm.expectRevert(); idle.totalAssets();
        vm.expectRevert(); idle.maxDeposit();
    }
    function testInvalidRouteAndUnauthorized() public {
        vm.expectRevert(MorphoV2YieldAdapter.InvalidLiquidityRoute.selector);
        new MorphoV2YieldAdapter(token,address(this),IMorphoVaultV2(address(externalVault)),address(0));
        vm.prank(address(0xB0B)); vm.expectRevert(BaseYieldAdapter.Unauthorized.selector); adapter.deposit(U);
    }
    function testFuzzAbsoluteCapHeadroom(uint256 x,uint256 y) public {
        uint256 cap=100*U+(x%500)*U;
        uint256 growth=(y%500)*U;
        externalVault.setCap(ids[0],100*U,cap,1e18);
        route.setExpected(100*U+growth);
        uint256 limit=cap-100*U;
        uint256 expected=limit>growth+2?limit-growth-2:0;
        uint256 other=400*U>growth+2?400*U-growth-2:0;
        if(expected>other) expected=other;
        eq(adapter.maxDeposit(),expected);
    }
}
