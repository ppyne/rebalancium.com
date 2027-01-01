# Fixed-weight Treasury Manager (0.44.0)

**Local/fork research only.** The manager is connected to the managed vault;
the original accounting vault remains idle-only. No public deployment,
actual funds, public investment product, oracle-driven signals or keeper.
See [operations](../OPERATIONS.md) and [Morpho guide](../adapters/MORPHO.md).

## Identity and authority

The manager is bound at construction to an ERC-20 asset and an already
deployed vault/controller contract. Its identity checks are structural, not
an authentication of native USDC or trusted source code. Each registered
adapter must identify exactly that asset and the manager as its controller.
The vault alone may fund, configure, rebalance and recover idle assets; there
is no owner EOA, arbitrary recipient, arbitrary call, proxy or rescue route.
The managed vault explicitly authorizes these operations and enforces
shareholder accounting and local liquidity policy. Adapter
implementations and controller code must be reviewed/authenticated before
any real funds are used.

## Configuration

`configure(Allocation[] next, uint16 idleBps)` explicitly replaces the
allowlist and fixed targets. Each `Allocation` contains an adapter reference,
a weight in basis points (10,000 = 100%) and an absolute cap in raw underlying
units. With intended native USDC, one USDC is 1,000,000 raw units.

- Adapter weights and idle weight must sum to exactly 10,000.
- At most eight adapters are allowed to bound on-chain loops. Duplicate
  adapters, incorrect asset/controller identities and invalid contracts revert.
- A newly registered adapter must be empty. Pre-funded positions require a
  separately designed migration; they cannot be silently incorporated.
- A funded adapter cannot be removed. Set its weight to zero, rebalance as
  liquidity permits and remove it only once its reported NAV is zero.
- A cap of zero disallows new investment and sets the effective target to
  zero. Lowering a cap does not guarantee immediate exit if assets are locked.
- Configuration has a monotonically increasing nonce and events listing the
  configured identities, weights, caps and idle target. Failed quotes revert
  configuration rather than hiding a position.

Initial state: no positions, 100% idle. `fund(assets)` pulls an exact amount
from the vault using its allowance; it does not allocate or mint shares.
`returnIdle(assets)` transfers exactly available idle cash back to the same
vault, even when a position quote fails. It never forces a protocol exit or
authorizes share redemption. This explicit recovery may reduce cash below
its configured target; the next rebalance attempts restoration.

## Accounting and targets

The manager's NAV is:

```
T = underlying.balanceOf(manager) + sum(adapter.totalAssets())
idleTarget = ceil(T * idleWeightBps / 10_000)
target[i] = min(floor(T * weightBps[i] / 10_000), cap[i])
```

All arithmetic is in raw integer units. Each distinct position is counted
once; do not also count the tokens it holds through its adapter. Caps may
leave idle cash above the idle target. Rounding dust remains idle. A
`snapshot()` gives total, idle, idle target, current positions and effective
targets in configured order. It and `totalAssets()` reject transient reads
during manager mutations. Unavailable valuations propagate errors; no
fabricated zero NAV or stale cached balance is substituted. Reported values
are not price oracles and do not guarantee redemption liquidity.

## Rebalancing

Only the bound vault may invoke `rebalance()`; no call is automatic.

1. Take a consistent starting NAV/target snapshot.
2. For each overweight position, withdraw the lesser of the excess and
   `maxWithdraw()`. Known illiquidity may prevent reaching a target.
3. Calculate available cash = max(0, idle cash minus the rounded-up idle
   target). For each underweight position, demand is the lesser of the deficit
   and `maxDeposit()`.
4. If cash covers all feasible demands, satisfy them. Otherwise distribute
   cash pro rata to those demands using floor rounding. This avoids giving
   the first position priority simply because of registry order. The sum
   never consumes the reserved idle amount; if the reserve could not be
   reached because of locks, do not invest more. Do not redistribute an
   unavailable target's allocation above other positions' effective targets.
5. Approve only the exact amount of each deposit and clear allowances after
   use. Check exact underlying movements and exact per-position NAV changes.
   Verify overall NAV conservation and expected positions after all operations.
6. Return withdrawal/deposit totals and `effectiveTargetsMet`; emit a
   `Rebalanced` event. False means known liquidity/capacity limitations or
   insufficient idle cash prevented the *capped* targets from being reached.
   It is not a transaction failure. Excess cash caused by caps is permitted.

Known limits may produce partial reallocation. Unexpected quote errors,
protocol reverts, transfer discrepancies or NAV changes revert the entire
call, including earlier adapter movements and allowances. No hidden fees,
slippage, liquidation discounts or multi-transaction intermediate accounting
are accepted at this stage. Real protocols may round or vary NAV during calls;
they require reviewed protocol-specific bounds rather than silently relaxing
this zero-friction conservation rule. Malicious adapters can falsify their
own valuation; the manager cannot authenticate an arbitrary position by
arithmetic alone.

### Local example (illustrative, not investment weights or yield)

With 1,000 mock USDC, 40/30/20% positions and 10% idle, targets are 400/300/200
USDC and 100 USDC idle. If the first gains 80 and the second loses 30, NAV
becomes 1,050. New targets are 420/315/210 and idle 105. The manager withdraws
60 from the first and deposits 45 and 10 in the other positions, retaining
105 idle and 1,050 total. There is no actual lending in this example.

## Testing

From the repository root with pinned Foundry/OpenZeppelin initialized:

```sh
make test-contracts
forge test --root contracts --offline --match-contract TreasuryManagerTest
forge test --root contracts --offline --fuzz-runs 4096
```

Tests exercise initial and changed weights, exact transfer/allowance checks,
cap constraints, rounding, authorization, registry safety, gains/losses,
partial and complete illiquidity, unavailable valuation, unexpected NAV,
rollback after earlier successful operations, transient read protection,
complete loss and repeated rebalances. Four bounded fuzz tests verify
conservation and allocation behavior under varying weights, caps, gains,
losses and liquidity, with 512 runs each by default. These are engineering
tests, not an independent audit or a complete invariant suite.

## Integrated liquidity and redemption policy (0.36.0)

`liquiditySnapshot()` returns NAV and liquid backing in the same call.
Liquid backing is manager cash plus the largest quoted withdrawable
amount per shared-liquidity group, each capped at position NAV. A tie
selects the first entry. The full NAV includes all positions. Failed quotes
revert. Underreporting is intentional; different groups may still overlap
indirectly, and execution is not guaranteed.
`returnLiquidity(assets)` is vault-only: it rejects zero amounts or inadequate
aggregate liquidity, consumes manager cash first and then withdraws the
shortfall from selected group representatives in registry order. It sends exactly the requested amount to the
bound vault and emits `LiquidityReturned(assets,liquidated)`. Any unexpected
token or position delta or NAV change reverts atomically. Manager NAV must
decrease by precisely the returned amount; the managed vault's combined NAV
does not change until an actual holder withdrawal. `returnIdle` remains
available as a known-cash recovery path even if adapter quotes fail.

The managed vault tests cover these calls, share pricing, illiquidity,
rollback and paused emergency operation. For deployment and usage see the
[operations runbook](../OPERATIONS.md). Protocol-specific review, complete production exit policy and independent
audit remain prerequisites for any live funds.

## Explicit rounding adjustment (0.37.0)

`adjustPosition(index,assets,invest,maxDrift)` is callable only by the bound
vault. The operator invokes `adjustTreasuryPosition` on the managed vault.
The requested tolerance cannot exceed 2 raw asset units. Investment respects
registered targets/caps and cash reserve. Exit respects reported value and
liquidity and returns proceeds to manager idle. Exact underlying movements,
unchanged other positions and absolute aggregate/position NAV drift are
checked; `PositionAdjusted` records before/after NAV. Ordinary rebalance and
holder exits remain exact. See [Morpho documentation](../adapters/MORPHO.md)
for rounding-related exit limitations and operational procedure.

Version 0.38.0 validates two external Morpho V2 positions in one manager
on a Base fork. See [V2 adapter](../adapters/MORPHO-V2.md) for capacity,
liquidity, gate and route boundaries. No new manager privileges are added.

Version 0.39.0 verifies a mixed Aave and Morpho V2 treasury on a Base fork,
without new manager privileges. The [Aave V3 adapter](../adapters/AAVE-V3.md)
uses actual indexed balances and the existing explicit rounding adjustment.

Version 0.40.0 validates simultaneous Spark, Aave and Morpho V2 positions
with an exact aggregate NAV and holder withdrawal on a Base fork. See the
[Spark guide](../adapters/SPARK.md). No new manager authority or accounting
changes; allow target headroom for raw-unit rounding during allocation.

Version 0.41.0 validates simultaneous Compound, Spark, Aave and Morpho V2
positions with aggregate NAV and exact holder withdrawal on a Base fork.
See the [Compound guide](../adapters/COMPOUND-V3.md). No new manager
privileges or accounting changes.

Version 0.42.0 validates simultaneous Fluid, Compound, Spark, Aave and
Morpho V2 positions with aggregate NAV and exact holder withdrawal on a
Base fork. See the [Fluid guide](../adapters/FLUID.md). No new manager
privileges or accounting changes. Version 0.43.0 adds minimum-aware allocation and grouped automatic recall.
See [consolidation](../CONSOLIDATION.md). Explicit investments below minimum
revert; automatic sizing leaves those amounts idle. Known minimums are
lower bounds, not an execution guarantee.

## Accounting telemetry and registry retirement (0.44.0)

`positionFlows(adapter)` records lifetime raw USDC supplied and recalled
via successful manager-mediated movements (including explicit adjustments).
Counters are atomic and retained after retirement. Direct donations are
not supply; cash-flow P/L includes them and realized rounding/losses.
Registration and removal require both zero NAV and no residual claim.
`accountingInProgress()` allows the bound read-only Observatory to reject
transient accounting. The manager still accepts mutations only from its vault;
role separation lives in the vault. See [Observatory](../observatory/README.md).
