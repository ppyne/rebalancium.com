# Changelog

## 0.47.0 - 2027-01-01

- Add self-recipient checked ERC-4626 deposit and redeem with positive minimum output and deadline, preserving existing NAV, reentrancy and liquidity checks.
- Add a local-only Ledger transaction panel: prepare, simulate, review, sign, verify recovered account and exact payload, separately broadcast and query receipt.
- Restrict execution to HTTP localhost and non-forked Anvil chain 31337 at 127.0.0.1:18545; no public signing support.
- Add disposable account funding script, contract tests, transaction codec tests and software-signed local round trip.
- Custom contract Clear Signing and physical hardware signing remain unverified; do not enable blind signing. No live funds or migration.

## 0.46.0 - 2027-01-01

- Add optional direct Ledger USB address verification using pinned official DMK, WebHID transport and Ethereum signer SDKs.
- Read connected address's underlying, managed shares, estimated value, allowance, exit limits and native gas balance at the verified observation block.
- No signature, transaction, secret input, wallet address persistence or automatic account polling.
- Build the optional static Ledger bundle locally; public read-only monitoring works without it.
- Pin same-major dependency security overrides; add six tests for read-only Ledger/account logic and document hardware validation and local Apache use.
- Contracts remain at 0.44.0; physical Ledger and browser smoke validation remain outstanding.

## 0.45.0 - 2027-01-01

- Add an independent static Treasury Observatory dashboard for Apache, no runtime dependencies.
- Decode and validate the 0.44.0 read-only ABI, chain ID, block hash and quote availability, using BigInt for accounting.
- Display NAV, share price, grouped liquidity, allocations, adapter cash-flow P/L, monitoring and deployment metadata.
- Add optional local IndexedDB history, charts, observed share-price returns, JSON and overview CSV export.
- Add dependency-free JavaScript unit tests, optional Playwright smoke test and installation instructions.
- Prioritize future direct Ledger integration, then Ledger through wallet extensions, then standalone extensions.
- Contracts remain at 0.44.0; no wallet connection, signing, production deployment or transactions.

## 0.44.0 - 2027-01-01

- Preserve external claims even if rounded NAV is zero; reject nonempty registration/retirement.
- Separate immutable governance from configurable execution and emergency guardian roles; role rotation while paused or before binding.
- Track lifetime exact adapter supply/recall flows, including explicit adjustments, with atomic rollback.
- Add read-only Treasury Observatory and JSON CLI: canonical NAV, liquidity, share value, target/actual weights, claim units, cash-flow P/L and availability masks.
- Enable Solidity optimization (200 runs) to keep deployed code below EIP-170; coherent redeployment required.
- Extend local regression, combined five-protocol fork validation and Anvil operating runbook.
- No production deployment, historical return calculation, automated trading or independent audit.

## 0.43.0 - 2027-01-01

- Consolidate the adapter interface with known minimum deposit and stable
  liquidity group quotes. Skip infeasible deficits and pro rata dust, recheck
  capacity at execution, and reject below-minimum manual investment.
- Count at most the largest individually withdrawable claim per shared group
  for automatic recalls; retain all positions in NAV. Align representative
  selection and execution. Preserve strict accounting and operator bounds.
- Add five targeted tests and a stateful accounting/rights/liquidity invariant
  with 128 x 64 handler calls, no unexpected reverts. 115 local tests,
  69,632 expanded fuzz cases, 8,192 stateful calls and 13 Base fork tests;
  the combined Morpho fork checks overlap protection. See CONSOLIDATION.md.
- ABI changes require coherent local redeployment. No new protocols,
  production deployment, or independent audit.

## 0.42.0 - 2027-01-01

- Add Fluid Lending fUSDC adapter: actual share NAV, shared Liquidity
  identity and physical cash, minimum deposit, withdrawal limit, reviewed
  Liquidity pause layout and preview-bounded exact cash/share movements.
  No collateral or separate reward position.
- Preserve manager/vault strict accounting and bounded operator adjustment.
  Add nine local tests including one fuzz test: 109 tests passed, including
  69,632 fuzz cases at 4,096 runs per fuzz test. All thirteen Base fork
  scenarios pass at block 77975036, including Fluid alone and combined
  Fluid/Compound/Spark/Aave/Morpho V2 accrual and exact holder exit.
- Document reviewed fixture, operation, layout compatibility and liquidity
  limitations. Next phase: consolidation and hardening. No real funds or
  public deployment.

## 0.41.0 - 2027-01-01

- Add Compound V3 Comet base-USDC supply-only adapter: actual indexed
  supply balance, signed-principal and debt guards, separate pause flags,
  conservative principal capacity, physical liquidity, exact cash movement
  and bounded raw-unit rounding. No borrow/delegation/collateral strategy.
- Preserve the manager and vault accounting/rounding policy. Add nine local
  tests including one fuzz test: 100 tests passed, including 65,536 fuzz cases
  at 4,096 runs per fuzz test. All eleven Base fork tests pass at block
  77975036, including standalone Compound and combined Compound/Spark/Aave/
  Morpho V2 accrual and exact holder exit with zero Compound debt.
- Document reviewed fixture, operational procedures and proxy/liquidity risks.
  No public deployment or real funds.

## 0.40.0 - 2027-01-01

- Add synchronous Spark Savings V1 sUSDC yield adapter with actual share
  NAV, PSM-inventory capacity/liquidity and preview-bounded deposit/withdraw
  overloads, exact asset/share movement and zero residual approval.
- Preserve the manager and vault accounting/rounding policy. Add seven local
  tests including one fuzz test: 91 tests passed, including 61,440 fuzz cases
  at 4,096 runs per fuzz test. All nine Base fork tests pass at block
  77975036, including standalone Spark and combined Spark/Aave/Morpho V2
  accrual and exact holder exit. Document verified fixture and operator
  procedure. No real funds or live deployment.

## 0.39.0 - 2027-01-01

- Add Aave V3 Origin supply-only yield adapter for a reviewed six-decimal
  reserve: actual indexed aToken NAV, scaled units, reserve-state/cap checks,
  accrued treasury and conservative pending debt interest, physical and
  virtual liquidity, exact transfers and temporary approvals. No borrowing;
  disable collateral upon supply and reject account borrowing flags.
- Preserve ordinary strict NAV checks and existing bounded operator rounding
  adjustment. Reject unsupported stable debt, identity or quote failures.
- Add eleven local tests (two fuzz tests); all 84 local tests pass with 4,096
  runs per fuzz test (57,344 cases). Add two Base fork tests for real Aave and
  combined Aave/Morpho V2 supply, time-warp accrual and exact holder exit.
  All seven fork tests pass at Base block 77975036. No public deployment,
  real funds, borrowing, rewards or investment recommendation.
- Document the contract, reserve semantics, deployment and operation.

## 0.38.0 - 2027-01-01

- Add a dedicated Morpho Vault V2 yield adapter for reviewed Blue market
  liquidity routes (or idle-only), independent of zero-valued V2 max views.
  Check gates, route identity/code hashes, all three cap IDs, relative and
  absolute limits, accrued allocation and actual exit-market liquidity.
- Reuse exact external share/token execution and existing bounded operator
  adjustment. Unreviewed routes stop investment and only idle liquidity is
  counted; no force-deallocation or arbitrary recipient.
- Add eight local tests including one fuzz test; all 73 local tests pass
  at 4,096 runs per fuzz test (49,152 cases). Add three V2 fork tests:
  Prime Instant, High Yield Instant and both combined in one manager.
  All five fork tests pass at Base block 77975036, including seven-day
  accrual measured in a separate transaction with unchanged share counts.
- Document the new adapter and update deployment/operations. No live
  deployment or actual funds, no general support for other V2 route types.

## 0.37.0 - 2027-01-01

- Add a dedicated Morpho V1/V1.1 ERC-4626 adapter with immutable identity,
  actual share NAV, conservative liquidity, exact token movement and
  temporary approvals; V2 max functions are not compatible.
- Add explicit operator-only position adjustment within target/caps and
  liquidity, bounded by two raw underlying units per call. True NAV is
  preserved as reported, other positions unchanged, no arbitrary receiver.
  Ordinary rebalance and shareholder exit paths retain exact checks.
- Add seven local tests (one fuzz test); all 65 tests pass with 4,096 runs
  per fuzz test (45,056 fuzz cases). Add an opt-in Base fork test profile,
  synthetic local balances and V1/V2 identity and compatibility tests.
  Both fork tests pass at Base block 77975036 (Cancun execution profile),
  including a seven-day local time advance with actual external accrual and
  unchanged share counts.
- Document operator workflow, limits, and fork procedure. No live deployment
  or funds, no V2 execution support.

## 0.36.0 - 2027-01-01

- Add a distinct ManagedRUSDCVault integrating ERC-4626 share valuation with
  vault idle cash and the entire manager NAV, without double counting.
- Bind the empty manager once; add explicit operator configuration, funding,
  rebalancing, pause, liquidity recall and idle recovery. No arbitrary
  withdrawal destination or privileged share issuance.
- Add manager liquidity snapshots and exact cash-first adapter liquidation.
  Conservative exits during illiquidity, atomic rollback and fail-closed quotes.
- Add ten integration tests, including two fuzz tests. All 58 tests pass
  locally with 4,096 runs per fuzz test (40,960 total fuzz cases).
- Document contract inventory, roles and deployment/configuration/operations;
  verify the local Anvil deployment and gain/loss/withdrawal demo. No live
  protocol integration, live assets or dashboard changes.

## 0.35.0 - 2027-01-01

- Add a standalone single-vault Treasury Manager with explicit adapter allowlist,
  basis-point weights, absolute position caps and a configurable idle target.
- Rebalance overweight positions first, then allocate feasible deficits pro rata
  when cash is scarce. Report unmet effective targets; retain rounding dust and
  unused capped cash; fail atomically on unexpected errors or NAV discrepancies.
- Restrict configuration, funding, rebalance and idle recovery to the bound
  controller. Exact temporary approvals, NAV accounting and registry safeguards.
- Add 20 local manager tests, including four bounded reproducible fuzz tests.
  All 48 tests passed in an expanded 4,096-run-per-fuzz-test suite.
- Keep the existing accounting vault, legacy token, mocks and adapter contracts
  unchanged. No integration with live assets, external protocols or real execution.

## 0.34.0 - 2027-01-01

- Add a separate single-vault, single-asset yield adapter interface and abstract
  base with immutable identities, vault-only exact transfers, reentrancy guard,
  liquidity/capacity checks and atomic failure handling.
- Add a test-only mock position with NAV distinct from locked liquidity, caps,
  gain/loss simulation and valuation/execution fault injection.
- Add 15 local adapter tests including two reproducible bounded conservation
  fuzz tests (512 runs each); all 28 contract tests pass locally.
- Preserve the existing vault, bookkeeping token and mock USDC unchanged.
  No treasury manager, real protocol adapters, allocation or deployment.

## 0.33.1 - 2027-01-01

- Replace the abandoned Ganache-based npm contract test stack with Foundry Forge
  and native Solidity 0.8.24; remove Ganache, solc-js, ethers.js and npm manifests
  from the contract workflow.
- Pin OpenZeppelin Contracts 5.4.0 by Git submodule commit; retain both smart
  contracts and the mock unchanged at their original paths.
- Port every prior test scenario to Solidity; add two bounded, reproducible
  conservation fuzz tests (512 runs each). Provide an isolated Make target.
- No changes to the simulator, dashboard, custody, deployment or yield strategy.

## 0.33.0 - 2027-01-01

- Implement an isolated ERC-4626 rUSDC accounting vault with 18-decimal shares,
  six-decimal underlying asset validation, virtual asset/share accounting and
  zero-share deposit protection using pinned OpenZeppelin Contracts.
- Add local EVM coverage for the four vault operations, transfers, permissions,
  simulated gains and losses, rounding and donation attack scenarios. Preserve
  the legacy bookkeeping contract and tests unchanged.
- Document prototype constraints, exact dependencies and reproducible local
  tests. Assets remain idle; no real lending yield, deployments, strategy
  adapters or dashboard integration are included.
- Document the long-term yield-bearing treasury, passive yield benchmark,
  self-directed and bounded automated allocation modes, and launch gates.
- Preserve the distinction between hypothetical asset-backed treasury shares
  and the existing personal rUSDC bookkeeping token.
- Link the research roadmap from the README and dashboard footer.
- Record the planned USDC-backed rUSDC vault on Base: fixed configurable
  allocation targets first, dynamic treasury optimization later; identify
  vault shares separately from the legacy bookkeeping token.

## 0.32.0 - 2026-12-31

- Add an optional private rUSDC contract registration for declared external USDC reserves on Base.
- Track non-transferable mint/burn units at the USDC mark, separately from spendable funds.
- Keep existing history and require manual reconciliation of reserve movements.
- Show conditional funding shortfalls and the rUSDC icon, without signing or execution.

## 0.31.1 - 2026-12-25

- Bound RPC response reads by method, allowing larger receipts and log queries.
- Report sanitized transport, JSON, object availability and response size failures.
- Back off on transient journal failures and shrink oversized log ranges without skipping transactions.
- Preserve existing databases, cursor and cron compatibility.

## 0.31.0 - 2026-12-25

- Unitize the selected portfolio to preserve drawdown and performance through explicitly accounted capital flows.
- Add append-only selected-sleeve flow classification and bounded finalized USDC microcredit reconciliation.
- Permit bounded, recent provisional pure USDC inflows while awaiting finality, without funding new risk.
- Display flow-adjusted metrics and a clear advisor action state; retain read-only shadow execution.

## 0.30.0 - 2026-12-25

- Add bounded adaptive transaction journal catch-up with independent durable batch commits, local worker exclusion, range reduction and retry delays.
- Keep existing journal databases and explicit scan span options compatible.
- Expose finalized backlog, coverage, scan range and retry diagnostics in the dashboard.
- Close SQLite connections explicitly in advisor and journal tests.

## 0.29.0 - 2026-12-24

- Add a read-only shadow portfolio advisor using corroborated paper market signals and actual selected wallet value.
- Apply profile-specific protection limits, gas, minimum leg and estimated friction guards.
- Display current indicative target and proposal in the self-custody workspace.
- Add opt-in material-change and cancellation email journal, separate from demo alerts.
- Halt on incomplete or changed market/wallet data, unreconciled movements and external flows. No executable quotes, signing or orders.

## 0.28.0 - 2026-12-24

- Add separate self-custody workspace with wallet selection, recent value chart, asset allocation, capital accounting and gas status.
- Add finalized registered ERC-20 transfer journal with persistent bounded cursor, receipt validation and known fee components.
- Associate discovered transactions with observed balance movement intervals without automatically classifying external flows.
- Keep paper and market views separate and all wallet operations read-only.

## 0.27.0 - 2026-12-24

- Add contract-specific USD marks, selected asset value and gas valuation for the registered wallet inventory.
- Persist private SQLite valuation history and detect net balance movements without assuming external cash flows.
- Add explicit deposit/withdrawal reconciliation, append-only corrections and estimated net gain only when reconciled.
- Expose stale and partial states, recent history and movement candidates in the read-only dashboard.

## 0.26.0 - 2026-12-24

- Add read-only native ETH planning budgets with chain-specific fee models.
- Display current reserve sufficiency, estimated shortfall and unavailable observations.
- Add opt-in shortage and recovery emails with persistent transition suppression and retry.
- No transaction submission, actual swap quotes or live trade proposals.

## 0.25.2 - 2026-12-24

- Add persistent material-change comparison and notification journal with configurable tolerances.
- Suppress repeats and minor drift; retain a stable Message-ID for retry and notify explicit changes/cancellations.
- Provide an opt-in demo-only CLI using the wallet's local notification recipient; no real portfolio proposals or automatic mail scheduling.

## 0.25.1 - 2026-12-24

- Prefer PublicNode for Base; fall back to the official endpoint only before address-bearing requests.
- Add sanitized RPC stage, provider and HTTP status diagnostics without leaking credentials.
- Retain the last complete snapshot and halt on wrong-chain or later RPC failures.
- Keep custom endpoints exclusive and all wallet operations read-only.

## 0.25.0 - 2026-12-24

- Add chain-specific ERC-20 registry with WBTC/WETH defaults and selectable cbBTC/cbETH alternatives.
- Keep native ETH separate as the gas asset for new sessions; retain legacy session preferences until explicitly changed.
- Observe all registered balances independently of asset selections, including both Base WBTC representations.
- Support timestamped asset preference changes and distinguish incomplete pre-upgrade observations.
- No swaps, gas budget estimates or real-wallet strategy execution.

## 0.24.0 - 2026-12-24

- Add local read-only EVM wallet sessions with timestamped profile preference changes.
- Observe native ETH, USDC and cbBTC on Base, Ethereum and Arbitrum; preserve the last valid snapshot on RPC failure.
- Add an opt-in dashboard view without publishing the address or recipient.
- Keep profile execution, signing and wallet notifications disconnected.

## 0.23.0 - 2026-12-24

- Add opt-in local email alerts for newly committed paper position changes, grouped by decision with a durable cursor.
- Support test and preview commands, explicit recipient/sender, retry after failed submission, and stable event IDs.
- Keep real wallets, credentials and transactions outside the application.

## 0.22.0 - 2026-12-24

- Add decision watch, exact latest paper trade legs, daily confirmation count, and causal per-asset market regime diagnostics.
- Show the next scheduled signal and fill check, and distinguish stale, skipped, waiting and completed paper events.
- Leave the frozen paper engine, execution and market monitor unchanged.

## 0.21.0 - 2026-12-24

- Add read-only per-account shadow comparison of the last 168 committed closes against exact-hour market polls.
- Separate coverage, divergence, halted consensus, exact Binance equality and timely reference observations.
- Keep existing paper execution, persistent sessions and the market monitor unchanged.

## 0.20.2 - 2026-12-24

- Add the approved three-ring mint and dark blue SVG logo to the observatory and browser favicon.
- Serve the self-contained logo on an explicit static route; retain dashboard security and the frozen engine.

## 0.20.1 - 2026-12-24

- Add opt-in IPv4 LAN binding and explicit HTTP Host allowlist for direct local network access.
- Keep loopback as default, reject unspecified LAN host names, and test the LAN access policy.

## 0.20.0 - 2026-12-24

- Add a local read-only portfolio and market-health web dashboard with native HTML, CSS and JavaScript.
- Read committed, checksum-verified paper snapshots and the market database without modifying them.
- Show portfolio value, allocations, decisions, trades, stale states, market providers and incident history.
- Restrict HTTP to loopback and explicit routes; retain the frozen 0.18.0 engine.

## 0.19.1 - 2026-12-24

- Close SQLite monitor connections explicitly on success and failure.
- Add connection lifecycle regression coverage for Python 3.13 ResourceWarning.

## 0.19.0 - 2026-12-24

- Add an independent Binance, Bybit and OKX hourly market-health monitor.
- Compare exact settled closes, require unambiguous complete-venue agreement, and detect revisions.
- Persist poll history, incident transitions, policy and hourly coverage in SQLite.
- Keep the 0.18.0 engine and existing paper sessions unchanged.

## 0.18.0 - 2026-12-24

- Add prospective individual paper sessions with public hourly market data and pinned engine.
- Support timestamped profile changes while preserving holdings, high-water mark and history.
- Reject incomplete data, suppress missed paper fills, and publish auditable snapshots.
- Expose hypothetical productive-cash APY and document operational failure policies.

## 0.17.0 - 2026-12-24

- Freeze four research profiles for qualification, joint shock/cost/delay scenarios and time-to-gain metrics.
- Add one-year fresh-start cohorts and micro-capital feasibility screening.
- Offline paper replay with equity, trade journal, and input hashes.
- Test deterministic prefix preservation and qualification reporting.

## 0.16.0 - 2026-12-23

- Micro-capital and fixed-fee sensitivity from 10 USD.
- Purchase-only fee ceiling, frozen delayed targets and synthetic price shocks.
- Predeclared floor, drawdown, cost and timing stress scenarios with periodic controls.
- Regression, delayed execution, shock and micro-account tests.

## 0.15.0 - 2026-12-23

- Optional fixed and trailing capital floors, drawdown control and gradual target recovery.
- Periodic low-exposure benchmark portfolios and continuous protection study.
- Floor breach diagnostics, causal targets and regression tests.
- Document future decision/execution separation and Reserve reference.

## 0.14.0 - 2026-12-23

- Optional causal EMA trend and smoothed momentum filters.
- Absolute entry and exit quorums for matched sensor ablation.
- Continuous nested-universe study without annual portfolio resets.
- Chronological prior-period filter selection diagnostics and passive controls.
- Filter causality, quorum, continuous metrics and selection tests.

## 0.13.0 - 2026-12-23

- Leave-one-sensor-out signal ablation without changing the observation calendar.
- Compact controller diagnostics and actual net cash-relative holding cycles.
- Numerically calibrated passive exposure, volatility and drawdown comparisons.
- Parallel signal quality study for up to twelve observed series.
- Deterministic calibration, cycle accounting and ablation tests.

## 0.12.0 - 2026-12-23

- Separate tradable assets and observation-only market sensors on a shared calendar.
- Paired held-only and all-series breadth/strength experiments.
- Eight low-exposure buy-hold and fixed-band controls.
- Paired return/drawdown and descriptive nearest-exposure comparison reports.
- Test observer causality, execution isolation, calendar alignment and parallel determinism.

## 0.11.0 - 2026-12-23

- Opt-in cash-start adaptive comparator and three hysteresis controllers.
- Independent entry and exit breadth thresholds and confirmation counts.
- Bounded SMA/momentum trend strength with variable exposure and volatility caps.
- Controller equity diagnostics and 35 predefined sensitivity scenarios.
- Causal transition, cash accounting, volatility and parallel study tests.
- Preserve the default portfolio behavior and previous study profiles.

## 0.10.0 - 2026-12-23

- Binary basket gate and adaptive cash/risk-off/risk-on basket strategies.
- Separate market-breadth thresholds with confirmed risk increases and immediate reductions.
- Optional covariance-based scaling for adaptive participation.
- Conditional upside and downside capture metrics against the full-risk basket.
- Reproducible 35-scenario multi-window study and deterministic parallel reports.
- Adaptive transition, capture, validation and study regression tests.

## 0.9.0 - 2026-12-23

- Multi-asset spot portfolios with one shared cash balance and exact common-close alignment.
- Causal centered covariance estimate and portfolio-level volatility scaling.
- Per-asset zero allocation exits and a breadth gate with confirmed reentry.
- Equal-sleeve fixed-band, buy-and-hold, cash and full-risk benchmarks.
- Actual all-cash durations, exits, entries, rejected legs, weights and correlation reports.
- Deterministic execution, fee reconciliation, gap, covariance and defensive-state tests.

## 0.8.0 - 2026-12-23

- Sampled annualized realized portfolio volatility and zero-target Sortino.
- Underwater durations, deepest drawdown recovery and time-weighted exposure.
- 81 predefined volatility, capital and cash-yield sensitivity scenarios.
- Complete cross-asset joint scenario counts and cash return comparisons.
- Frozen baseline profile for later, unexamined evaluation periods.
- Deterministic risk metric and sensitivity regression tests.

## 0.7.0 - 2026-12-22

- Deterministic hourly regime sensitivity driver using the existing C++ engine.
- 24 single-axis/baseline and 68 interaction-profile scenarios.
- Common-date multi-asset comparisons with preserved cost assumptions and controls.
- Detailed, scenario-level and asset-level CSV reports without performance selection.
- Bounded parallel runs, hourly input validation, and report safety tests.

## 0.6.0 - 2026-12-22

- Causal SMA, EMA, momentum, combined trend and volatility-adjusted allocation experiments.
- Fixed-band, buy-and-hold, cash and risky-asset controls on matching evaluation dates.
- Calmar ratio, equity and signal reports, and fee-aware trade journals.
- Synthetic tests for signal lag, future-data isolation, accounting and cost gates.

## 0.5.0 - 2026-12-22

- Continuous walk-forward portfolio accounting with carried holdings and cash accrual.
- Shared fee-adjusted execution logic and charged allocation changes.
- Allocation-only, buy-and-hold, cash and risky-asset benchmarks.
- Equity curve, transaction journal, CAGR, sampled global drawdown and Sharpe reports.
- Deterministic reconciliation and boundary tests.

## 0.4.0 - 2026-12-22

- Rolling chronological walk-forward analysis with disjoint test intervals.
- Reusable optimizer for training-only candidate selection in each fold.
- Per-fold CSV and optional aggregate robustness CSV.
- Validation win rate, mean/median excess, drawdown, costs and parameter stability.
- Tests for chronological isolation, deterministic worker results and summary accuracy.
- Independent fold accounting; continuous equity and switching costs remain future work.

## 0.3.0 - 2026-12-22

- Deterministic multithreaded C++17 grid optimizer for weights, bands and steps.
- Chronological training/validation split with training-only ranking.
- Relative buy-and-hold benchmark for each target weight.
- Optional minimum trade notional and maximum total relative transaction cost.
- Regression tests for worker determinism, holdout isolation and execution filters.

## 0.2.0 - 2026-12-22

- Public spot-market archive downloader with no API credentials.
- SHA-256 verification, incremental monthly cache, and atomic CSV output.
- Minute, hourly and daily candles, including the 2025 timestamp transition.
- Strict gap and duplicate detection with explicit opt-in for missing quotes.
- Offline downloader regression tests and English usage documentation.
- Downloaded data and caches excluded from version control.

## 0.1.0 - 2026-12-22

Initial offline portfolio backtesting prototype, adapted from Rebalance Lab.

- C++17 command-line simulator.
- Periodic and allocation-band rebalancing.
- Cash and risky-asset benchmarks, buy-and-hold comparison.
- Fixed and proportional trading costs, configurable cash yield.
- CSV import and result export.
- Historical sample and regression tests.
