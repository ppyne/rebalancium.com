# Rebalancium contributor instructions

- Use English for source code, comments, documentation, user interfaces,
  commit messages, and test descriptions.
- Respect the existing BSD-3-Clause license.
- Keep the C++17 core portable across Linux ARM64, Linux x86-64, and macOS.
- Prefer GNU Make and minimal dependencies.
- Keep backtesting deterministic and explicitly document modelling assumptions.
- Run `make test` before committing changes to the simulator.
- Never store private keys, credentials, wallet secrets, or private financial
  data in this public repository.
- Keep research simulation separate from real transaction execution.

- Preserve the distinction between the current research prototype and the
  future treasury and execution concepts in `VISION.md`. Do not present planned
  features as implemented or change the personal rUSDC bookkeeping semantics
  into an investment claim. Review the security and regulatory launch gates
  before proposing any public investment functionality.

- The planned yield-bearing rUSDC vault uses fixed configurable treasury
  allocation weights first. Dynamic optimization is a later research phase.
  The legacy rUSDC and planned vault shares must be distinguished by chain
  ID and contract address, not ticker; never reinterpret the legacy balance.

- Use Foundry Forge for Solidity tests (`make test-contracts`); no npm-based
  contract test stack. Keep the native compiler and OpenZeppelin dependency
  pinned, preserve offline tests and never broadcast from test workflows.

- Keep concrete yield adapters single-asset and single-controller with no
  arbitrary withdrawal recipient. Distinguish reported NAV from liquidity;
  failed valuations are errors, never zero balances. Use mocks only until
  concrete integrations and treasury-level controls are reviewed.

- The standalone treasury manager uses fixed capped basis-point weights,
  explicitly approved adapter identities, an idle target and exact local
  conservation checks. Do not connect real funds or relax NAV/transfer checks
  without reviewing integrated redemption liquidity and protocol-specific risk.

- Maintain contract-level documentation and the deployment/configuration/
  operations runbook whenever changing contract interfaces or behavior.
  Keep mock deployments strictly on disposable local Anvil. Managed vault NAV
  counts manager NAV once and must never equate unknown valuations with zero.

- Distinguish Morpho V1/V1.1 and V2: do not infer V2 capacity or liquidity
  from its zero-valued ERC-4626 max functions. Keep the opt-in Base fork
  profile read-only to the RPC, with synthetic local balances and no broadcast.
  Preserve strict ordinary NAV checks; explicit operator rounding adjustments
  are bounded to two raw units per call and report actual NAV.

- For V2, allow only independently verified Blue liquidity routes or idle-only;
  use cap IDs, gate checks and actual exit-market liquidity. Do not guess
  capacity or force-deallocate. Test V2 accrual across separate transactions.

- Aave V3 integration is supply-only, without debt delegation or borrowing;
  verify reserve and aToken identity, borrowing bits, disable supplied
  collateral, respect physical/virtual liquidity and accrued supply caps.
  No assumption that aToken/pool proxies are immutable implementations.

- Spark Savings V1 sUSDC is a synchronous PSM-backed vault, not SparkLend
  or asynchronous Spark Prime/V2. Verify proxy implementation, PSM and rate
  provider; use preview-bounded overloads and actual share NAV. Treat PSM
  inventory/withdrawal capacity separately from NAV; no direct USDS custody.

- Compound V3 integration is base-USDC supply-only. A Comet base withdrawal
  can borrow; always enforce the positive claim and check signed principal
  and debt before/after execution. Respect independent pause flags, actual
  cash and principal limits; no collateral strategy, delegation or rewards.

- Fluid Lending fUSDC is supply-only; verify the shared Liquidity identity,
  storage layout, minimum deposit and protocol withdrawal limits. Bound
  liquidity by actual shared cash; never assume shared pool capacity is
  independent. Consolidate and harden before adding more protocol families.

- Respect known adapter minimum deposits and shared-liquidity groups. Never
  sum overlapping exit quotes; count every position's NAV once. Keep the
  stateful invariant target restricted to bounded handler actions, unexpected
  reverts fatal, and document conservative underreporting and remaining risks.

- Treasury Observatory is read-only. Distinguish invalid quotes from observed
  zeros; never price shares from partial NAV. Keep adapter lifetime flows
  atomic, preserve residual claims on retirement, and keep configuration,
  execution and guardian authority separate. Maintain the operations runbook,
  pinned compiler optimizer settings and deployable bytecode sizes.

- Keep treasury-observatory/ standalone and static with native JavaScript;
  use BigInt for accounting and explicitly mask unavailable quotes. No
  transaction or wallet calls in the read-only dashboard. Keep secrets out
  of static configuration. Run its Node unit tests and maintain Apache docs.
  Future signing integration should prioritize direct Ledger, then Ledger
  through Rabby/MetaMask, then standalone extensions.

- Reuse the canonical SVG branding in web/rebalancium.svg and web/rusdc.svg
  in the standalone Treasury Observatory. Keep its local assets/ copies
  synchronized and identify managed shares by chain ID and contract address,
  not exclusively by icon or ticker.

- Maintain Ledger integration as an optional local static bundle. Only
  device-verified public addresses and explicit read-only account queries
  in 0.46.0; never request secrets, sign messages, approve or broadcast.
  Pin SDK/build dependencies with the lockfile, audit and review overrides,
  and require physical hardware validation before expanding functionality.

- 0.47.0 local transaction research is separate from public read-only monitoring.
  Restrict transaction execution to disposable non-forked Anvil on loopback.
  Require atomic minimum-output/deadline protection, exact allowance, verified
  recovered signer and reviewed payload, separate signing/broadcast and receipt.
  Never require blind signing; custom contract Clear Signing and physical
  hardware validation are release gates. No real funds.
