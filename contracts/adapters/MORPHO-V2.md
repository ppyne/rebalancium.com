# Morpho Vault V2 adapter (0.38.0)

**Local/fork research only. No live deployment, keys, or funds.** This adapter
supports reviewed V2 vaults whose normal liquidity route is a compatible
Morpho Blue Market V1 adapter (including the reviewed legacy variant) or
whose liquidity adapter is zero. It does not support arbitrary V2 adapter types,
force deallocation, in-kind exits, reward claims, or external price oracles.

## Interface and trust boundary

`MorphoV2YieldAdapter(asset, manager, vaultV2, reviewedAdapter)` inherits
V1's exact ERC-4626 deposit/withdraw implementation and actual share NAV;
it overrides both capacity/liquidity views. The V2 max functions themselves
return zero and are not used in the calculations. The supplied reviewed
liquidity adapter must exactly match the vault's current route at deployment
(or zero), identify the vault/asset, and identify the Blue core and IRM.
The adapter and core code hashes are pinned at construction. This is
structural identity and a route-change guard, not independent code
authentication. The operator must verify the exact external vault,
route, core, IRM, source/bytecode and curator/gates before registration.
No new route can be approved in place: an unreviewed route blocks new
investments and only idle vault cash can back regular external withdrawals.
A zero route supports idle-only operations; a new supported market on the
same verified route is read dynamically. Route data, Blue market identity,
loan token, IRM, cap IDs and registration are validated every quote. Unknown
routes return conservative limits; malformed/failing quote calls can revert
and are handled fail-closed by the managed vault.

| Interface | Meaning |
| --- | --- |
| `v2()`, `morpho()` | Same immutable external V2 vault |
| `reviewedLiquidityAdapter()`, `reviewedLiquidityCodeHash()` | Pinned route identity/hash |
| `blue()`, `blueCodeHash()`, `adaptiveCurveIrm()` | Reviewed Blue core/hash and market IRM |
| `positionShares()` | Actual V2 share balance |
| `totalAssets()` | Adapter idle cash + V2 convertToAssets(actual shares) |
| `maxDeposit()` | Independently calculated conservative V2 capacity |
| `maxWithdraw()` | Independently calculated liquid backing, capped by NAV |
| `deposit`, `withdraw` | Manager-only; exact cash and verified external share deltas; temporary allowance |

## Capacity

New deposits require both receive-share and send-asset gates to accept
our adapter. No liquidity route means assets remain idle in the V2 vault;
the uint128 accounting limit still applies. For a supported Blue route,
decode the five-field MarketParams from liquidityData, verify the expected
three distinct allocation identifiers (adapter, collateral, market), and
read the Blue market and route's expected supply assets. For every ID:

```
growth = max(expectedSupplyAssets - recordedMarketAllocation, 0)
limit = min(absoluteCap, floor(referenceNAV * relativeCap / 1e18))
remaining = max(limit - recordedAllocation - growth, 0)
```

If relativeCap equals 1e18, the protocol treats it as uncapped and only the
absolute cap is used. Reference NAV is current NAV, conservatively limited
by firstTotalAssets when nonzero in the transaction. Intersect all three
remaining capacities and uint128 bounds; leave two raw units of cap headroom.
Do not credit unrecognized market losses as cap space. A market with no
initial supply is not supported. These estimates are conservative snapshots,
not execution guarantees; external state, gates, rounding, rate or balances
can change, and unexpected protocol reverts roll back.

## Ordinary withdrawal liquidity

First count underlying held by the Rebalancium adapter itself. If the V2
send-share or receive-asset gate denies our adapter, only this cash is
available. Otherwise include V2 vault idle USDC, capped by previewRedeem
of the actual held V2 shares, plus liquidity from the **single normal exit
market** encoded by liquidityData. Market liquidity is the minimum of:

- Blue market stored supply assets minus borrow assets (interest accrues
  to both; no speculative forecast of additional liquidity);
- actual underlying cash at the Blue core;
- the route's expected supply position in that market.

A positive consistent recorded allocation for each cap ID is required for
market liquidation. No other markets, forceDeallocate or penalty-bearing
exits are counted. The result is capped by share entitlement and NAV.
An unreviewed/replaced route contributes zero market liquidity; idle
cash remains usable where gates permit. Quote failures are not zero NAV.

## Rounding, gates and operational limits

Use the existing explicit operator adjustment when integer rounding would
fail ordinary strict accounting. The maximum remains two raw USDC units
per call (not a general slippage guarantee). Strict shareholder exits can
still revert if external liquidation changes NAV by rounding; pre-position
idle cash before exits. The manager continues to enforce caps, cash targets,
position deltas, no arbitrary recipient, and atomic rollback. A future
route-changing curator, blocked gates, failed external valuation or loss
of liquidity can still block exits. Do not register multiple copies of the
same external vault without reviewing shared valuation effects.

Vault V2 accrues interest once per transaction (firstTotalAssets); a time
warp in the same transaction is not evidence that interest did or did not
accrue. The fork tests use Foundry setUp for investment/exit, followed by
a separate test call and a seven-day local time advance with transient
accrual cleared. No actual yield is earned; intervening markets stay frozen.

## References and test fixtures

- [Morpho deposit/withdrawal and capacity documentation](https://docs.morpho.org/developers/earn/tutorials/assets-flow/)
- [Morpho Vault V2 source](https://github.com/morpho-org/vault-v2/blob/main/src/VaultV2.sol)
- [Market adapter source](https://github.com/morpho-org/vault-v2/blob/main/src/adapters/MorphoMarketV1AdapterV2.sol)
- [Morpho V2 liquidity model](https://docs.morpho.org/learn/concepts/vault-v2/)
- [Steakhouse Prime Instant](https://www.steakhouse.financial/docs/products/vault-products/current/prime-instant)
- [Steakhouse High Yield Instant](https://www.steakhouse.financial/docs/products/vault-products/current/high-yield-instant)

Verified on the Base fork at block **77975036**, not recommended investments:

| V2 vault | External address | Normal liquidity route |
| --- | --- | --- |
| Prime Instant USDC | `0xbeef0e0834849aCC03f0089F01f4F1Eeb06873C9` | `0xfDd31Cdf6712c47A4e67037D9F2E35587f5404C0` |
| High Yield Instant USDC | `0xbeeff7aE5E00Aae3Db302e4B0d8C883810a58100` | `0xfaAF20a032Aefada97278C165345B6bE1AfC18c2` |

See [operations](../OPERATIONS.md#base-v2-fork-research-0380) for commands.
At a different block curator settings, capacity, idle liquidity or route
may change. A failed fork test must not be hidden or treated as a successful
deployment. Before live use, independently audit integrations, cumulative
loss/slippage and liquidity policy, permissions, governance, and risk.

Reference run: 73 offline tests passed with 4,096 runs per fuzz test
(49,152 fuzz cases); all five Base fork tests passed, including three new
V2 scenarios. NAV in raw USDC before/after seven-day local warp:

| Scenario | Before | After |
| --- | ---: | ---: |
| Prime V2 after partial exit | 89999999 | 90032548 |
| High Yield V2 after partial exit | 89999999 | 90039688 |
| Combined Prime and High Yield (40 USDC each, remainder idle) | 99999998 | 100072236 |

Both external and rUSDC share counts remained unchanged; the combined test
also verifies aggregate NAV against the sum of the two actual conversions
and cash, recalls 5 USDC from each, and performs a 10 USDC holder withdrawal.
These are local frozen-state accrual measurements, not real gains or forecasts.
