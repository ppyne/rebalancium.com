# Fluid Lending fUSDC adapter (0.43.0)

**Local/fork research only.** No public deployment, real funds, production
readiness, borrowing, leverage, reward claims or guaranteed return.
This adapter is for Fluid Lending fUSDC on Base, not Fluid collateral
vaults, DEX positions, LP tokens or other base assets.

## Base fixture

Chain ID 8453, fork block 77975036. Observed through read-only RPC.

| Component | Address |
| --- | --- |
| Native USDC (6 decimals) | `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913` |
| Fluid fUSDC (6 decimals) | `0xf42f5795D9ac7e9D757dB633D693cD548Cfd9169` |
| Shared Fluid Liquidity | `0x52Aa899454998Be5b000Ad077a46Bbe360F4e497` |
| Lending Factory (reported by fToken) | `0x54B91A0D94cb471F37f949c60F7Fa7935b551D03` |

Sources: [official fUSDC deployment](https://github.com/Instadapp/fluid-contracts-public/blob/main/deployments/base/fToken_fUSDC.json),
[Liquidity deployment](https://github.com/Instadapp/fluid-contracts-public/blob/main/deployments/base/Liquidity.json),
[fToken source](https://github.com/Instadapp/fluid-contracts-public/blob/main/contracts/protocols/lending/fToken/main.sol),
[Liquidity storage layout](https://github.com/Instadapp/fluid-contracts-public/blob/main/contracts/libraries/liquiditySlotsLink.sol).
At the fixture block, the exchange quote for one fUSDC was 1.149571 USDC,
the minimum deposit was two raw USDC units and global Liquidity status was
normal. These values can change. The fToken's ERC-1967 implementation slot
was zero; do not assume conventional ERC-1967 proxy semantics. Fluid
Liquidity uses its own proxy architecture and upgradeable modules.

## Contract and accounting

Deploy `adapters/FluidYieldAdapter.sol:FluidYieldAdapter` with
`(USDC, manager, fUSDC, Liquidity)` after the managed vault and manager
are deployed and bound. Immutable `asset()`, `vault()` (manager),
`fluid()` and `liquidity()` identify the position. The constructor and
NAV/capacity/liquidity quotes check that the fToken reports the expected
underlying and shared Liquidity, six share decimals and nonzero exchange
prices. These checks do not authenticate code or future upgrades.

The adapter holds actual fUSDC shares; underlying liquidity is held at
Fluid Liquidity, not at the fToken. Adapter NAV is:

```
USDC.balanceOf(adapter) + fUSDC.convertToAssets(fUSDC.balanceOf(adapter))
```

All amounts returned to the manager are raw USDC. The manager counts the
value once. `positionShares()` returns the actual fToken share balance, not
an internal deposit counter. The claim may be illiquid or impaired.
Any yield embedded in Fluid's conversion rate is counted; there are no
separate incentive-token claims or prices.

- Capacity: fToken `maxDeposit(adapter)` plus protocol pause checks.
  `minimumDeposit()` exposes the fToken's significant minimum deposit.
  If the cap is below the minimum, return zero. Reject a deposit below
  the minimum rather than rounding it up. Since 0.43.0 the manager skips known below-minimum automatic allocations
  and rejects below-minimum explicit investments.
- Exit: idle cash plus the minimum of fToken `maxWithdraw(adapter)`,
  `previewRedeem(positionShares())`, and actual shared Liquidity cash,
  capped at NAV. The fToken max includes the protocol's withdrawal limit.
  Multiple adapters using the same Liquidity address share a group; since
  0.43.0 automatic recall counts only the largest individual exit quote.
  Different group liquidity is not guaranteed independent.
- Pause checks use `readFromStorage` with the reviewed Fluid Liquidity
  layout: status low byte at slot 1 (1 normal), token config mapping slot
  5 (supply/withdraw bits at 252/253), protocol/token supply mapping slot
  8 (two-bit pause at 254; legacy bit 255 maps to both paused). Supply and
  withdrawal flags are tested separately. Closed exit allows idle cash
  only; NAV is not artificially zeroed. Storage layout is a compatibility
  assumption, not a future-proof interface: re-review modules on upgrade.
- Only the manager can call adapter deposit/withdraw. Use fToken's bounded
  overloads with the immediate preview as minimum minted / maximum burned
  shares. Approve only the exact underlying amount; clear allowance.
  Reject incorrect cash/share movement, zero shares or failed quotes.
- Existing manager strict normal-operation NAV policy is unchanged.
  Use explicit `adjustTreasuryPosition(index, assets, invest, maxDrift)`
  only for reviewed raw-unit rounding, at most two raw asset units per call.
  A larger difference or failure reverts; no general slippage allowance.
- Events: `FluidDeposited(assets, shares)` and
  `FluidWithdrawn(assets, shares)`, plus base adapter and manager events.

## Verification and operating procedure

See [operations](../OPERATIONS.md#base-fluid-fork-research-0420).
Register an empty adapter through the vault operator, configure targets
and caps, fund with synthetic fork USDC, verify minimum, capacity,
target headroom, status and liquidity. On exit recall with a bounded
adjustment if necessary, recover idle USDC and perform exact holder
withdrawal. If the minimum, protocol liquidity or rounding prevents an
operation, stop; do not bypass the bounds.

Nine local tests include one fuzz test covering share NAV, gain/loss,
minimum deposit, cap, shared cash, pause flags, identity, authorization,
quote/execution failure and exact transfers. The mock models an ERC-4626
position and independently mocked shared cash; it is not a Liquidity
implementation or simulation of correlated borrower solvency.
Two Base fork tests validate Fluid alone and Fluid/Compound/Spark/Aave/
Morpho V2 combined. Seven-day local time warps changed NAV from 89.999998
to 90.040308 USDC and 99.999995 to 100.064681 USDC respectively; holder
supply stayed fixed and subsequent exact withdrawals succeeded.
These are historical fork simulations, not future yields or earned money.

Monitor fToken and shared Liquidity modules, storage layout, exchange rates,
withdrawal limits, minimum deposit, shared physical cash, governance,
bad debt, depegs and USDC restrictions. Protocol diversification does not
eliminate correlated exposures. Do not rely on quote availability alone.
No automatic keeper, production governance or independent audit.

## Next phase

Consolidate the six protocol-specific adapters (five protocol families)
and managed vault before adding any further protocol: cross-adapter
invariants, minimum/maximum bounds and shared liquidity, incident controls,
reconciliation/observability, deployment tooling, independent review.
