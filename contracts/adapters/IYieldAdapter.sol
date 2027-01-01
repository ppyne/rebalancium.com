// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.24;

/// @notice Common interface for an isolated, single-vault, single-asset position.
/// @dev All amounts are raw underlying token units. Quotes are snapshots, not
///      commitments: unavailable or unreliable valuations must not be reported
///      as zero. Only trusted, conventional ERC-20 assets are in scope.
interface IYieldAdapter {
    event Deposited(address indexed vault, uint256 assets);
    event Withdrawn(address indexed vault, uint256 assets);

    function asset() external view returns (address);
    function vault() external view returns (address);

    /// @notice Current underlying-denominated position value, including any
    ///         uninvested underlying held by the adapter. Not a price oracle.
    function totalAssets() external view returns (uint256);
    /// @notice Actual external claim units (shares or indexed principal), not USDC NAV.
    /// @dev Zero for a purely cash-backed adapter; never sum across adapters.
    function positionUnits() external view returns (uint256);
    /// @notice Whether cash or an external claim remains, even if its NAV rounds to zero.
    function hasPosition() external view returns (bool);

    /// @notice Smallest known admissible nonzero deposit in raw asset units.
    /// @dev A lower bound, not an execution or rounding guarantee.
    function minimumDeposit() external view returns (uint256);
    /// @notice Stable nonzero key for positions potentially sharing exit liquidity.
    /// @dev The manager counts at most the largest individual quote per group.
    function liquidityGroup() external view returns (bytes32);
    /// @notice Conservative additional deposit capacity, in underlying units.
    function maxDeposit() external view returns (uint256);
    /// @notice Conservative underlying liquidity available to this adapter now.
    function maxWithdraw() external view returns (uint256);

    /// @notice Pull exactly assets from the vault using its allowance and invest.
    /// @dev Only the bound vault; zero amounts or insufficient capacity revert.
    function deposit(uint256 assets) external;
    /// @notice Return exactly assets to the bound vault, or revert atomically.
    /// @dev No arbitrary receiver or partial withdrawals; only the bound vault.
    function withdraw(uint256 assets) external;
}
