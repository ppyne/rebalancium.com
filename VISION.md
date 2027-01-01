# Rebalancium — Long-term vision

**Preserve capital. Participate in growth. Minimize friction.**

Status: proposed research roadmap, not a live investment product, guaranteed
return, public offer, custody service or delegated execution service.
The current observatory and backtester remain research tools. Version 0.33.0
implements a separate [local ERC-4626 accounting prototype](contracts/README.md)
with idle assets only; no lending adapters, actual yield, or public deployment.
Version 0.33.1 migrates its local test toolchain to Foundry without changing
contract behavior. Version 0.34.0 defines the separate
[yield adapter interface and mock position](contracts/adapters/README.md),
including exact vault-only transfers, NAV versus available liquidity, and
failure simulation. Version 0.35.0 implements a separate
[Treasury Manager](contracts/treasury/README.md) with fixed capped allocations,
idle targets, liquidity-limited mock rebalancing, and exact NAV conservation.
Version 0.36.0 connects a separate managed ERC-4626 vault to that manager:
share valuation reflects combined vault cash and managed position NAV,
with conservative liquidity limits and exact atomic exits. The original
accounting vault stays idle-only. The [local operating runbook](contracts/OPERATIONS.md)
includes a reproducible Anvil deployment. Version 0.37.0 adds the first protocol-specific adapter for MetaMorpho V1/V1.1,
with real share valuation, conservative max quotes and bounded operator
rounding adjustments (strict regular exits unchanged). A separate Base
fork test profile is included. Version 0.38.0 adds a dedicated V2 adapter
for reviewed Blue liquidity routes, independent cap/gate/liquidity checks
and combined Prime Instant/High Yield Instant Base fork validation. Version
0.39.0 adds Aave V3 Origin supply-only integration and combined Aave/Morpho
NAV verification on a Base fork. Version 0.40.0 adds Spark Savings V1 sUSDC
and verifies aggregate NAV across Spark, Aave and Morpho V2. Version 0.41.0
adds Compound V3 USDC supply-only integration and a four-protocol combined
NAV/exit fork test. Version 0.42.0 adds Fluid Lending fUSDC and
five-protocol combined NAV/exit validation. Consolidation, invariant tests,
observability and operational hardening precede additional adapters or
dynamic allocation. Version 0.43.0 adds minimum-aware allocation,
shared-liquidity grouping and stateful cross-adapter invariant testing.
Version 0.44.0 implements claim-preserving retirement, configurable execution
and guardian roles and the initial [Treasury Observatory](contracts/observatory/README.md).
Historical performance, dynamic allocation and production governance are still
research tasks. General
slippage, unsupported V2 route types, production governance and audit remain open.

## Investment thesis

Capital waiting for favourable market conditions should not necessarily
remain idle. Rebalancium aims to combine a productive stablecoin treasury
with a quantitative allocation engine that seeks to participate in favourable
market regimes while controlling downside, costs and execution risk.

The proposed baseline is the realized net return of a comparable passive
treasury allocation. The strategy seeks to improve on that benchmark over
appropriate horizons, not to promise a minimum return or protect principal.
Market losses, costs, defaults, depegs and smart-contract failures can reduce
the value of any investment below its starting value and its benchmark.

## Proposed architecture

- **Treasury:** evaluate diversified, explicitly approved lending and savings
  positions, potentially using existing protocols such as Aave, Morpho or
  Compound. These are research candidates, not approved investments.
- **Treasury shares (rUSDC):** the agreed target is a separate, USDC-backed,
  yield-bearing ERC-4626 vault on Base whose ERC-20 share symbol is rUSDC.
  Deposits would mint shares and withdrawals would redeem shares according
  to actual net asset value and available liquidity. Yield is reflected in
  the USDC value per share, not by automatically increasing share balances.
  Losses and fees can reduce that value. A secondary market price may diverge
  from net asset value.
- **Market oracle:** verifiable price and market data with freshness, deviation
  and failure checks; separate market data from the quantitative strategy
  engine, which produces signals and target weights.
- **Strategy profiles:** transparent, versioned allocation rules, risk limits,
  cash targets and rebalance parameters. Different pooled strategies require
  separate accounting and share classes or vaults where appropriate.
- **Execution:** a separate layer for transaction construction, validation,
  signing and settlement, with explicit permissions and bounded authority.
  Never assume a market signal itself authorizes spending.

The current rUSDC contract is a personal, non-transferable bookkeeping
indicator of declared external reserves. It is not asset-backed or redeemable
and must not be used to hold investor assets or repurposed as this proposed
treasury share. Although the planned vault shares use the same rUSDC symbol,
the two instruments must have distinct contract addresses and identities
(chain ID plus contract address). The existing bookkeeping contract and its
accounting semantics remain unchanged; integrations must explicitly
distinguish them and never infer backing from the symbol alone.

## Treasury Observatory and self-custodial wallet access

- Implemented in 0.45.0: independent static single-page Observatory hosted by Apache,
  with native browser JavaScript, read-only JSON-RPC, exact BigInt
  accounting, optional IndexedDB history and exports. No mandatory
  server-side application, database, wallet or signing capability.
- 0.46.0 implements optional direct Ledger USB address verification with
  the official SDK, user-confirmed device address, read-only balance,
  allowance and redemption-limit inspection. No signing or transactions.
  The optional bundle is built locally and physical hardware validation
  remains outstanding. The public monitoring application works without it.
- Wallet roadmap priority: (1) direct Ledger hardware signing via the
  official browser SDK, with supported browsers/devices and clear signing;
  (2) Ledger through Rabby or MetaMask; (3) standalone Rabby and MetaMask
  connections. First implement read-only account connection and verified
  balances/allowance/redeemable value. Extension discovery will use
  EIP-6963/EIP-1193; handle network/account changes and preserve public
  disconnected observation. Direct Ledger support is an isolated optional
  bundled component, not a mandatory backend.
- 0.47.0 implements checked deposit and redemption plus local-only experimental
  transaction preparation, hardware signing adapter and separately confirmed
  broadcast. Software-signed disposable Anvil round trip passes; physical
  transaction signing and clear display of custom contract methods remain
  unverified. Reject blind signing. Public access remains read-only.
- Subsequent phase: user-initiated ERC-4626 deposit and redemption from
  the connected wallet, initially on disposable Anvil or a test network.
  Verify chain ID and approved deployment identity, asset, decimals,
  limits, pause and valuation status. Preview output and gas, request
  exact necessary allowance rather than unlimited approval, simulate
  transactions, show recipient and amounts, and require explicit wallet
  confirmation. Check receipts and refresh accounting after settlement.
  Implement and test atomic minimum-share / minimum-asset or maximum-input
  protections before enabling real funds; previews alone do not enforce
  slippage limits. Respect liquidity-limited exits; no guaranteed return.
- Never request seed phrases or private keys, import secret material,
  persist signing authority, or require blind signing. Hardware and
  extension integration must pass independent security and release gates.

Transaction functionality must be separate from the read-only Observatory
and disabled for unreviewed deployments. No live deposit or public
investment functionality until the technical, operational and legal gates
below are met. The managed ERC-4626 share, not the legacy bookkeeping
token, is the intended deposit receipt.

## Treasury allocation strategy

**Phase one: fixed, operator-configurable target weights.** The personal
prototype targets native USDC on Base with a separate ERC-4626 vault.
Allocate deposits among explicitly approved lending positions by configured
percentage weights, subject to position limits and available liquidity.
Candidate protocols are Aave, Morpho and Compound; exact markets and weights
remain to be selected and validated. No leverage, dynamic yield chasing or
market timing inside the treasury in this phase. Target weights may drift
as yields, deposits and withdrawals change; a separately authorized,
bounded rebalance can restore them. Validate weights, account for idle USDC,
and model fees and liquidity constraints. Never assume a target can be
achieved when withdrawals or deposits into an underlying position are
unavailable.

**Phase two: dynamic treasury optimization.** Only after the fixed-weight
prototype is tested and its risks are understood, research automated
allocation among eligible lending positions using net yield, risk, liquidity,
costs and concentration constraints. Compare it against the fixed-weight
baseline. Require explicit authorization and technical review before enabling
automated execution. This is separate from the market-regime strategy that
may allocate capital to volatile assets.

The initial use case is personal own-capital experimentation, starting on
Base Sepolia or a suitable local test environment. No live third-party
capital or public issuance is part of phase one.

## Investor modes (proposed)

1. **Treasury only:** retain passive exposure to the treasury and its actual
   variable net yield; no automatic exposure to volatile assets.
2. **Self-directed:** users choose a profile or interpret generic market
   signals, redeem treasury shares when needed, execute trades themselves,
   and can subsequently return proceeds to the treasury. User-specific
   recommendations are a distinct feature requiring legal review.
3. **Automated:** users explicitly opt into a strategy and authorize defined,
   revocable execution limits, eligible assets, maximum exposure, slippage,
   and other risk controls. Capital committed to a strategy must be accounted
   for separately from treasury-only capital. No automatic transfer or trade
   without valid authority. This mode is subject to additional legal,
   operational and security review.

Participants must be able to identify exactly what backs their holdings.
Pooled positions and individually controlled accounts must not share
unreconciled balances, liabilities or performance histories. Returns from
risk-taking belong to the relevant strategy, not indiscriminately to all
treasury-only holders.

## Economics and measurement

Use a passive benchmark with the same starting capital, treasury weights,
valuation currency and cash-flow timing. Model variable rates, withdrawals,
gas, slippage, protocol fees and any future Rebalancium fees. Compare
time-weighted returns, drawdown, volatility, liquidity and downside risk.
For illustration only, treasury positions with 60% and 40% weights and
annualized yields of 4% and 6% have an indicative gross weighted rate of
4.8% before costs and changes in weights or rates. No quoted rate is a
guarantee; the actual realized return may be negative.

Report the net asset value and cash flows of each sleeve. Do not double count
interest, mark-to-market gains, external reserve declarations or deposits.
Fees, if any, must be transparent and modeled before launch. A strategy may
underperform the passive treasury or lose capital.

## Development gates

1. Research and simulation: add a variable-yield treasury benchmark to
   deterministic backtests, compare profiles on independent periods and
   simulate adverse rates, depegs, liquidity, oracle and execution failures.
2. Personal observation: reconcile real holdings and declared reserves
   without custody or transactions. Test on a test network before creating
   a separate treasury-share proof of concept.
3. Personal, own-capital experimentation only after technical review:
   assess vault accounting, rounding and donation attacks, withdrawal
   conditions, price feeds, access control, emergency exit, position limits
   and smart-contract risk. Keep secrets out of the repository.
4. Production readiness: independent audits, monitoring, incident response,
   upgrade and governance disclosure, adversarial testing and operational
   controls. Audits do not eliminate risk.
5. Before any public solicitation, issuance, pooled third-party assets,
   personalized advice or automated management, obtain jurisdiction-specific
   legal classification and determine the applicable authorizations and
   operating model. Consider an appropriately authorized partner where
   applicable. Issuance, custody, advice, order execution and discretionary
   management are separate activities for this assessment. Open source,
   self-custody, a DAO or foreign incorporation alone does not establish a
   regulatory exemption. Do not activate public investment functionality
   before satisfying the applicable gates.

The lending adapter design, liquidity and allocation controls, production
contract design, legal classification, underlying markets, initial weights,
jurisdiction and commercial terms remain undecided.
