// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {BaseYieldAdapter} from "../adapters/BaseYieldAdapter.sol";

/// @notice LOCAL TESTS ONLY. A cash-backed model of a lending position.
/// @dev Underlying stays in this adapter. MockUSDC mint/burn represents gain or
///      loss. Locked assets model illiquidity; they are still part of NAV.
///      Do not deploy or use with real assets. No real lending is performed.
contract MockYieldAdapter is BaseYieldAdapter {
    address public immutable simulator;
    uint256 public depositCap = type(uint256).max;
    uint256 public lockedAssets;
    uint256 private minAmount = 1;
    bytes32 private groupOverride;
    bool public failInvest;
    bool public failDivest;
    bool public failQuotes;

    error UnauthorizedSimulator();
    error SimulatedInvestFailure();
    error SimulatedDivestFailure();
    error SimulatedQuoteFailure();

    constructor(IERC20 asset_, address vault_) BaseYieldAdapter(asset_, vault_) {
        simulator = msg.sender;
    }

    modifier onlySimulator() {
        if (msg.sender != simulator) revert UnauthorizedSimulator();
        _;
    }

    function setMinimumDeposit(uint256 minimum) external onlySimulator { require(minimum != 0, "zero minimum"); minAmount = minimum; }
    function setLiquidityGroup(bytes32 group) external onlySimulator { groupOverride = group; }
    function minimumDeposit() public view override returns (uint256) { return minAmount; }
    function liquidityGroup() public view override returns (bytes32) {
        return groupOverride == bytes32(0) ? super.liquidityGroup() : groupOverride;
    }
    function setDepositCap(uint256 cap) external onlySimulator { depositCap = cap; }
    function setLockedAssets(uint256 amount) external onlySimulator { lockedAssets = amount; }
    function setQuoteFailure(bool fail) external onlySimulator { failQuotes = fail; }
    function setFailures(bool invest, bool divest) external onlySimulator {
        failInvest = invest;
        failDivest = divest;
    }

    function _totalAssets() internal view override returns (uint256) {
        if (failQuotes) revert SimulatedQuoteFailure();
        return IERC20(asset).balanceOf(address(this));
    }

    function _depositCapacity() internal view override returns (uint256) {
        uint256 value = _totalAssets();
        return value < depositCap ? depositCap - value : 0;
    }

    function _liquidAssets() internal view override returns (uint256) {
        uint256 value = _totalAssets();
        return value > lockedAssets ? value - lockedAssets : 0;
    }

    function _invest(uint256) internal view override {
        if (failInvest) revert SimulatedInvestFailure();
    }

    function _divest(uint256) internal view override {
        if (failDivest) revert SimulatedDivestFailure();
    }
}
