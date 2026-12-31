# Rebalancium — Long-term vision

**Preserve capital. Participate in growth. Minimize friction.**

Status: proposed research roadmap, not a live investment product, guaranteed
return, public offer, custody service or delegated execution service.
The current observatory and backtester remain research tools.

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
- **Treasury shares:** investigate a separate asset-backed share (working
  name: Rebalancium Treasury Shares; symbol undecided), potentially using an
  ERC-4626 vault. Deposits would mint shares and withdrawals would redeem
  shares according to actual net asset value and available liquidity.
  The share price would reflect realized underlying gains, losses and fees.
  A secondary market price may diverge from net asset value.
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
treasury share.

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

The eventual design, legal classification, underlying assets, symbol,
jurisdiction and commercial terms remain undecided.
