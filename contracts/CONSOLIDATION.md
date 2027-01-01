# Treasury consolidation — 0.43.0

**Research only.** This is an internal engineering review and a first
stateful invariant campaign, not an external audit, formal proof, or
approval for real funds. No new protocol or production deployment.

## Findings and changes

1. **Minimum-aware allocation.** Previously a small target deficit could be
   below Fluid's significant minimum and revert a whole otherwise feasible
   rebalance. `IYieldAdapter.minimumDeposit()` now describes the known
   lower bound. The base returns one raw unit unless specialized. Fluid
   queries its significant minimum; Morpho and Spark use a one-share
   mint preview. Base rejects below-minimum deposits and returns zero
   capacity if max is smaller than min. The manager skips infeasible
   deficits before pro rata sizing and skips post-sizing dust, rechecks
   capacity before each nonzero supply, and rejects explicit adjustments
   below minimum. Unspent budget remains idle; do not round up or
   redistribute implicitly. The lower bound is not a guarantee of
   nonzero shares, exact rounding, or successful execution: in particular
   Aave and Compound retain the one-raw-unit generic lower bound.
2. **Shared liquidity.** Previously the sum of individual exit quotes
   could count the same pool several times. `liquidityGroup()` is a stable,
   nonzero grouping identifier. Idle manager cash plus the largest
   individual quote per group defines automatic recall liquidity.
   All positions still count independently in NAV. Automatic recall
   chooses the largest quote, first registry entry on ties, then executes
   representatives in registry order. The operator can still explicitly
   recall a different position under the existing bounded adjustment
   rules and recover idle. Rebalance excess liquidation rechecks each
   adapter independently as it executes.
3. **No relaxing accounting.** Exact holder cash movement, strict regular
   NAV conservation, operator-only rounding tolerance of at most two
   raw asset units, registration/weight/cap rules, allowance reset and
   fail-closed NAV are unchanged.

Group policy: default distinct adapter address; Aave pool, Compound Comet,
Fluid Liquidity address; all reviewed Morpho V1/V2 and all Spark positions
respectively use a conservative family-wide key. Known related positions
are therefore not added together in an automatic liquidity quote.
This can underreport actual accessible cash, particularly across independent
markets in the same family. It does NOT prove independence between different
groups or guarantee execution in the face of indirect shared exposures,
price/rounding changes, pause, token restrictions or adverse transactions.
An unexpected failure is still atomic; never fall back to a fabricated NAV.

## Test coverage

- Five deterministic tests: pre-sizing minimum, pro rata minimum, grouped
  quote/recall, tie behavior and explicit alternate-position exit.
- Stateful handler with five mocked positions (two in the same group) and
  two shareholders. 128 sequences of 64 actions (8,192 randomized handler
  calls, no unexpected reverts), with independent ghost accounting.
  Operations include issuance, asset/share exits, share transfers, funding,
  recall, rebalance, reweight/caps, locks/minimums, gain/loss, pause and
  quote failure with known idle recovery. Some calls are deliberate no-ops
  when their preconditions are not met; this is not 8,192 transactions on a chain.
  After each step verify aggregate NAV, independent conservation of deposits,
  gain/loss and exits, total share supply, grouped liquidity, holder
  liquidity limits, weights, residual allowances and pause/fail-closed behavior.
- All existing unit/fuzz tests and pinned Base fork scenarios retained.
  The two-Morpho V2 fork additionally verifies that grouped liquidity is the
  largest separate quote, not the sum, while both positions retain full NAV.
- No live deployment, secrets, keeper or protocol risk model. The stateful
  harness uses local cash-backed doubles, not real protocol insolvency,
  adversarial upgrades, or all possible call interleavings.

## Remaining review items

Prioritize claim-preserving registry retirement (a rounded zero NAV is not
necessarily zero external shares), per-adapter significant minimum/rounding
for indexed protocols, repeated operator-adjustment drift, cross-family
shared or correlated liquidity and loss, independently verified protocol
identity/upgrade monitoring, ERC-4626 limit and economic edge cases,
emergency governance and a reconciliation/observability layer. The current
immutable operator model does not provide production role separation or
a complete emergency exit mechanism. Unknown NAV deliberately blocks share
issuance and redemption, even when some cash is available; recover known idle
without issuing or burning shares. No real money until independent audit and
operational review.

## Compatibility

This release changes the adapter interface. Recompile and redeploy the
managed vault/manager and adapters as a coherent R&D set; do not mix old
deployed adapter ABIs with the new manager. The bookkeeping token and
dashboard are unchanged. No live migration is provided.

## Follow-up (0.44.0)

Residual external claims now prevent registration/retirement at zero NAV;
role separation and known-idle guardian recovery are implemented with immutable
governance and opt-in distinct roles. Lifetime flows and the [Treasury
Observatory](observatory/README.md) provide initial read-only reconciliation.
The previous remaining-review list is historical; production governance,
incident procedures for irrecoverable claims, cross-family liquidity and risk,
independent audit, broader adversarial tests and historical analytics remain open.
