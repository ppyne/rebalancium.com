// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {CompoundV3YieldAdapter, ICompoundV3Comet, CometTotalsBasic} from "../adapters/CompoundV3YieldAdapter.sol";
import {BaseYieldAdapter} from "../adapters/BaseYieldAdapter.sol";
import {MockUSDC} from "../mocks/MockUSDC.sol";
import {TestBase} from "./TestBase.sol";

/// @dev Indexed base-supply test double. Not a complete Comet implementation.
contract MockComet is ICompoundV3Comet {
    address public baseToken;
    uint8 public constant decimals = 6;
    uint64 public constant baseIndexScale = 1e15;
    uint64 public index = baseIndexScale;
    mapping(address => int104) public principal;
    uint104 public aggregate;
    bool public isSupplyPaused;
    bool public isWithdrawPaused;
    bool public failQuote;
    bool public badExecution;
    bool public forceDebt;

    constructor(IERC20 token) { baseToken = address(token); }
    function setIndex(uint64 next) external { index = next; }
    function setPauses(bool supply_, bool withdraw_) external { isSupplyPaused = supply_; isWithdrawPaused = withdraw_; }
    function setFaults(bool quote, bool bad, bool debt) external { failQuote = quote; badExecution = bad; forceDebt = debt; }
    function setPrincipal(address account, int104 p) external { principal[account] = p; }
    function setAggregate(uint104 a) external { aggregate = a; }
    function setBaseToken(address a) external { baseToken = a; }
    function userBasic(address a) external view returns (int104, uint64, uint64, uint16, uint8) {
        return (principal[a], 0, 0, 0, 0);
    }
    function totalsBasic() external view returns (CometTotalsBasic memory) {
        return CometTotalsBasic(index, baseIndexScale, 0, 0, aggregate, 0, uint40(block.timestamp), 0);
    }
    function balanceOf(address a) public view returns (uint256) {
        require(!failQuote, "quote unavailable");
        return principal[a] > 0 ? uint256(uint104(principal[a])) * index / baseIndexScale : 0;
    }
    function borrowBalanceOf(address a) external view returns (uint256) {
        // Deliberately round debt to zero to test the signed-principal guard.
        return principal[a] < -1 ? uint256(uint104(-principal[a])) : 0;
    }
    function supply(address asset, uint256 amount) external {
        require(!isSupplyPaused && asset == baseToken, "supply disabled");
        uint256 beforeNominal = balanceOf(msg.sender);
        require(IERC20(asset).transferFrom(msg.sender, address(this), amount));
        int104 old = principal[msg.sender];
        int104 next = int104(int256((beforeNominal + amount) * baseIndexScale / index));
        principal[msg.sender] = badExecution ? old : next;
        if (!badExecution) aggregate += uint104(next - old);
        if (forceDebt) principal[msg.sender] = -1;
    }
    function withdraw(address asset, uint256 amount) external {
        require(!isWithdrawPaused && asset == baseToken, "withdraw disabled");
        uint256 beforeNominal = balanceOf(msg.sender);
        int104 old = principal[msg.sender];
        // Model the dangerous Comet behavior, including a possible borrow.
        if (amount > beforeNominal || forceDebt) principal[msg.sender] = -1;
        else {
            int104 next = int104(int256((beforeNominal - amount) * baseIndexScale / index));
            principal[msg.sender] = badExecution ? old : next;
            if (!badExecution) aggregate -= uint104(old - next);
        }
        require(IERC20(asset).transfer(msg.sender, amount));
    }
}

contract CompoundV3YieldAdapterTest is TestBase {
    uint256 constant U = 1e6;
    MockUSDC token;
    MockComet market;
    CompoundV3YieldAdapter adapter;

    function setUp() public {
        token = new MockUSDC(6);
        market = new MockComet(token);
        adapter = new CompoundV3YieldAdapter(token, address(this), market);
        token.mint(address(this), 10000 * U);
        token.approve(address(adapter), type(uint256).max);
    }
    function testIdentityAndExactSupplyWithdrawal() public {
        eq(adapter.asset(), address(token)); eq(adapter.vault(), address(this)); eq(address(adapter.comet()), address(market));
        adapter.deposit(100 * U);
        eq(adapter.positionPrincipal(), 100 * U); eq(adapter.totalAssets(), 100 * U);
        eq(token.allowance(address(adapter), address(market)), 0);
        adapter.withdraw(40 * U);
        eq(adapter.positionPrincipal(), 60 * U); eq(adapter.totalAssets(), 60 * U);
        adapter.withdraw(60 * U);
        eq(adapter.positionPrincipal(), 0); eq(adapter.totalAssets(), 0);
    }
    function testInvalidMarketAndChangedIdentity() public {
        vm.expectRevert(CompoundV3YieldAdapter.InvalidMarket.selector);
        new CompoundV3YieldAdapter(token, address(this), ICompoundV3Comet(address(0)));
        MockComet other = new MockComet(new MockUSDC(6));
        vm.expectRevert(CompoundV3YieldAdapter.InvalidMarket.selector);
        new CompoundV3YieldAdapter(token, address(this), other);
        market.setBaseToken(address(other));
        vm.expectRevert(CompoundV3YieldAdapter.InvalidMarket.selector); adapter.totalAssets();
    }
    function testAccrualAndActualLiquidity() public {
        adapter.deposit(100 * U);
        market.setIndex(11e14);
        eq(adapter.positionPrincipal(), 100 * U); eq(adapter.totalAssets(), 110 * U);
        eq(adapter.maxWithdraw(), 100 * U); // claim exceeds physical cash
        token.burn(address(market), 80 * U);
        eq(adapter.maxWithdraw(), 20 * U); eq(adapter.totalAssets(), 110 * U);
        token.mint(address(adapter), 5 * U);
        eq(adapter.maxWithdraw(), 25 * U); eq(adapter.totalAssets(), 115 * U);
        adapter.withdraw(4 * U); eq(adapter.positionPrincipal(), 100 * U);
    }
    function testIndependentPauseFlagsAndIdleWithdrawal() public {
        adapter.deposit(100 * U);
        market.setPauses(true, false);
        eq(adapter.maxDeposit(), 0); eq(adapter.maxWithdraw(), 100 * U);
        vm.expectRevert(); adapter.deposit(U);
        adapter.withdraw(U);
        market.setPauses(false, true);
        require(adapter.maxDeposit() > 0, "supply should remain open");
        eq(adapter.maxWithdraw(), 0); eq(adapter.totalAssets(), 99 * U);
        token.mint(address(adapter), U);
        eq(adapter.maxWithdraw(), U); adapter.withdraw(U);
        vm.expectRevert(); adapter.withdraw(U);
    }
    function testPrincipalCapacityAndInvalidIndex() public {
        market.setAggregate(type(uint104).max - 7);
        eq(adapter.maxDeposit(), 7);
        vm.expectRevert(); adapter.deposit(8);
        market.setAggregate(0);
        market.setPrincipal(address(adapter), type(int104).max - 3);
        eq(adapter.maxDeposit(), 3);
        market.setIndex(1);
        vm.expectRevert(CompoundV3YieldAdapter.InvalidMarket.selector); adapter.maxDeposit();
    }
    function testCannotBorrowAndNegativePrincipalFailsClosed() public {
        adapter.deposit(100 * U);
        token.mint(address(market), 100 * U);
        vm.expectRevert(); adapter.withdraw(100 * U + 1);
        eq(adapter.positionPrincipal(), 100 * U);
        market.setPrincipal(address(adapter), -1);
        vm.expectRevert(CompoundV3YieldAdapter.DebtDetected.selector); adapter.totalAssets();
        vm.expectRevert(CompoundV3YieldAdapter.DebtDetected.selector); adapter.maxDeposit();
        vm.expectRevert(CompoundV3YieldAdapter.DebtDetected.selector); adapter.maxWithdraw();
    }
    function testUnexpectedDebtAndPrincipalRollBack() public {
        adapter.deposit(100 * U);
        uint256 cash = token.balanceOf(address(this));
        market.setFaults(false, false, true);
        vm.expectRevert(CompoundV3YieldAdapter.DebtDetected.selector); adapter.withdraw(U);
        vm.expectRevert(CompoundV3YieldAdapter.DebtDetected.selector); adapter.deposit(U);
        market.setFaults(false, true, false);
        vm.expectRevert(CompoundV3YieldAdapter.UnexpectedPrincipalDelta.selector); adapter.deposit(U);
        vm.expectRevert(CompoundV3YieldAdapter.UnexpectedPrincipalDelta.selector); adapter.withdraw(U);
        eq(adapter.positionPrincipal(), 100 * U); eq(token.balanceOf(address(this)), cash);
        eq(token.allowance(address(adapter), address(market)), 0);
    }
    function testAuthorizationAndQuoteFailure() public {
        vm.prank(address(0xB0B)); vm.expectRevert(BaseYieldAdapter.Unauthorized.selector); adapter.deposit(U);
        vm.prank(address(0xB0B)); vm.expectRevert(BaseYieldAdapter.Unauthorized.selector); adapter.withdraw(U);
        vm.expectRevert(BaseYieldAdapter.ZeroAmount.selector); adapter.deposit(0);
        vm.expectRevert(BaseYieldAdapter.ZeroAmount.selector); adapter.withdraw(0);
        market.setFaults(true, false, false);
        vm.expectRevert(); adapter.totalAssets();
        vm.expectRevert(); adapter.maxWithdraw();
    }
    function testFuzzIndexedNAVAndExactCash(uint256 a, uint256 i, uint256 w) public {
        a = 10 + a % (1000 * U);
        market.setIndex(uint64(1e15 + i % 1e15));
        adapter.deposit(a);
        uint256 nav = adapter.totalAssets();
        require(nav <= a && a - nav <= 2, "supply rounding");
        eq(nav, market.balanceOf(address(adapter)));
        w = 1 + w % adapter.maxWithdraw();
        uint256 beforeCash = token.balanceOf(address(this));
        adapter.withdraw(w);
        eq(token.balanceOf(address(this)), beforeCash + w);
        uint256 afterNAV = adapter.totalAssets();
        require(nav >= afterNAV + w && nav - afterNAV - w <= 2, "withdraw rounding");
        eq(market.borrowBalanceOf(address(adapter)), 0);
    }
}
