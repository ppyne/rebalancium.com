# Rebalancium

An open-source quantitative portfolio engine for algorithmic rebalancing,
historical backtesting, and future decentralized execution.

**Version:** 0.47.0 (checked managed vault and local Ledger transactions; market dashboard 0.32.0; core 0.18.0) | **License:** BSD-3-Clause |
**Website:** [rebalancium.com](https://rebalancium.com)

**Preserve capital. Participate in growth. Minimize friction.**

Rebalancium is a research and prospective paper-trading prototype. It can
read public market data, but does not connect to wallets, place orders,
or execute blockchain transactions.

## Long-term vision

Rebalancium aims to combine a yield-bearing treasury with quantitative,
risk-aware allocation. The planned yield-bearing rUSDC token will represent
shares in a separate USDC-backed ERC-4626 vault on Base. Its value per share
would reflect the net return of underlying lending or savings positions while
capital awaits favourable market conditions. The first personal prototype
will use fixed, configurable allocation weights across approved positions;
dynamic yield and risk optimization is a later research phase. Investors could choose their own strategy
profile and act independently on market signals, or explicitly delegate
bounded execution to an automated strategy.

The target is to make idle capital productive and seek incremental
risk-adjusted performance over a comparable passive treasury benchmark.
Neither the benchmark nor principal nor excess performance is guaranteed.
The treasury, signals and execution are separate components.

See [Project vision and roadmap](VISION.md) for the proposed economic model,
investor modes, security boundaries and regulatory launch gates. This is
research, not an available investment product, offer or live execution
service. The existing personal rUSDC bookkeeping token is not this future
asset-backed share, even though both use the same symbol. Distinguish the
contracts by chain ID and address, never by symbol alone.

The original experimental [rUSDC ERC-4626 accounting vault](contracts/README.md)
remains idle-only. Version 0.36.0 introduces `ManagedRUSDCVault.sol`, whose NAV
includes its cash and the entire [Treasury Manager](contracts/treasury/README.md)
portfolio. The manager uses fixed capped targets and liquidity-aware exits.
Version 0.37.0 adds a [Morpho V1/V1.1 ERC-4626 adapter](contracts/adapters/MORPHO.md)
and an explicit bounded-rounding operator adjustment, with local tests and an
opt-in Base fork test profile. Version 0.38.0 adds a dedicated
[Morpho Vault V2 adapter](contracts/adapters/MORPHO-V2.md) for verified Blue
liquidity routes, independent cap/gate/liquidity calculations and combined
Prime/High Yield fork tests. Version 0.39.0 adds the
[Aave V3 supply-only adapter](contracts/adapters/AAVE-V3.md), including index-aware
capacity, physical and virtual liquidity, and combined Aave/Morpho fork tests.
Version 0.40.0 adds the [Spark sUSDC adapter](contracts/adapters/SPARK.md)
with PSM-limited liquidity, bounded share execution and a combined
Spark/Aave/Morpho V2 Base fork test.
Version 0.41.0 adds the [Compound V3 supply-only adapter](contracts/adapters/COMPOUND-V3.md)
with indexed principal, a strict no-borrow boundary and combined four-protocol
Base fork NAV and exit tests.
Version 0.42.0 adds the [Fluid fUSDC adapter](contracts/adapters/FLUID.md)
with shared Liquidity, minimum deposit and pause checks, verified together
with Compound, Spark, Aave and Morpho V2. The next phase is consolidation
and hardening, rather than adding more protocol families. Version 0.43.0
starts [treasury consolidation](contracts/CONSOLIDATION.md): minimum-aware
allocation, conservative shared-liquidity groups and stateful invariants.
Version 0.44.0 protects residual claims, separates governance, execution and
guardian permissions, and adds the read-only [Treasury Observatory](contracts/observatory/README.md)
with block-consistent NAV, cash flows, liquidity and explicit availability flags.
The [deployment and operations runbook](contracts/OPERATIONS.md) includes
a reproducible local Anvil demo. No actual yield or public-chain deployment
is included; the existing bookkeeping token and dashboard remain unchanged.

## Treasury Observatory Dashboard (0.45.0–0.47.0)

The independent [static Treasury Observatory Dashboard](treasury-observatory/README.md)
reads the 0.44.0 contract through browser JSON-RPC, with block verification,
local IndexedDB history, exact raw-unit accounting, allocation and historical
charts, monitoring and exports. Apache serves static files; no backend or
database server is required. 0.46.0 adds optional direct Ledger USB address verification and read-only account balances; 0.47.0 adds checked deposit/redeem and an experimental local Anvil transaction flow. Public network execution remains disabled.

## Build and test

Requires a C++17 compiler and Make. Python 3 is required for the test suite and the optional market data downloader. No third-party Python packages are needed.

```sh
git clone https://github.com/ppyne/rebalancium.com.git
cd rebalancium.com
make
make test
./rebalancium --help
```

The target platforms are Linux (ARM64 and x86-64) and macOS.

## Usage

```sh
./rebalancium data/btc_2025.csv
```

Customize the simulation:

```sh
./rebalancium data/btc_2025.csv --capital 1000 --weight 30 \
  --fee-bps 10 --fixed-fee 0.10 --cash-apy 2 \
  --thresholds 1,2,3,5,7.5 --output results.csv
```

Results are written to stdout in CSV format; diagnostics go to stderr.
Cash APY is an assumed constant effective annual yield, not a quoted or
guaranteed DeFi rate.

## Input data

Supply a comma-separated UTF-8/ASCII file with two columns, dot decimal
notation, strictly increasing timestamps and positive prices. The optional
header is `timestamp,price`. Blank lines and lines starting with # are ignored.

```csv
timestamp,price
2025-01-01T00:00:00Z,93000.00
2025-01-01T00:01:00Z,93120.50
2025-01-01T00:02:00Z,93080.00
```

Dates in YYYY-MM-DD format are also accepted, interpreted as midnight UTC.
The `--step` argument counts input intervals, not elapsed minutes:
60 means one hour only if quotes are spaced exactly one minute apart.
Irregular intervals are supported; cash accrual uses elapsed time
on a 365.25-day basis.

The included example uses 13 monthly BTC/USD closing prices from December
2024 to December 2025, not minute-level quotes.
Source: [StatMuse Money](https://www.statmuse.com/money/ask/bitcoin-price-chart-by-month-dec-2024-to-dec-2025).
Dates label closing days; no intraday timestamp is inferred from this data.

## Download historical market data

The optional downloader retrieves monthly spot-market candle archives from
[Binance Public Data](https://github.com/binance/binance-public-data).
It requires neither an account nor an API key.

```sh
python3 scripts/fetch_prices.py --symbol BTCUSDC --interval 1h --from 2025-01 --to 2025-12
./rebalancium data/downloads/BTCUSDC-1h-2025-01_2025-12.csv
```

For minute-level data, use `--interval 1m`. Supported intervals are
1m, 5m, 15m, 1h, 4h and 1d. The month range is inclusive; only published
monthly archives are available. For example, five years of hourly BTC/USDT
quotes can be requested with:

```sh
python3 scripts/fetch_prices.py --symbol BTCUSDT --interval 1h --from 2021-01 --to 2025-12
```

- Each ZIP archive is verified against the provider's SHA-256 checksum.
- Cached archives are reused only when their checksums match. Request an
  explicit re-download with `--refresh`; this can pick up provider corrections.
- Downloads and completed CSV outputs are written atomically. An unsuccessful
  conversion leaves a previous output file unchanged.
- Missing candles, duplicates, invalid dates and non-positive prices are
  rejected by default. `--allow-gaps` permits missing candles only; no
  synthetic quotes are inserted. Unavailable monthly archives still fail.
- Closing prices are timestamped at the end of their candle, not its opening,
  to avoid making the closing price available before it is known.
- Historical millisecond and microsecond timestamps are both accepted.

The downloader reads only public market data, not account or wallet data.
BTCUSDC prices are quoted in USDC; BTCUSDT prices are quoted in USDT.
The simulator uses dollar-labelled fields and assumes the quote asset is
a stable unit of account. USDT and USDC are not interchangeable with actual
USD, and the model does not simulate their depegs. Choose the pair and
historical range explicitly; no symbol substitution is performed.
Spot exchange prices are a research proxy, not historical DEX execution prices.

The cache (`.cache/binance/`) and generated CSVs (`data/downloads/`)
are excluded from Git. Verify data provider terms before redistribution.
The repository's software license does not grant rights to third-party data.

Run `python3 scripts/fetch_prices.py --help` for all options.

## Strategies

- `cash`: 100% cash, with optional yield.
- `risky_asset`: 100% volatile asset.
- `buy_hold`: initial allocation without rebalancing.
- `periodic`: restore the target allocation at each observation interval
  selected by --step, when feasible.
- `band_Xpp`: restore the target allocation when the absolute allocation
  deviation reaches X percentage points (not the relative price change).

All strategies share identical inputs. Initial purchase and final liquidation
costs are excluded. The last observation can trigger a rebalance if it
coincides with a check. Final values are marked to market, not cash proceeds.

## Strategy optimizer

The C++17 optimizer evaluates a discrete grid of target allocations, band
thresholds and checking frequencies, using the same engine as the ordinary
simulator. It parses the market data once and distributes the independent
simulations across worker threads (four by default on a Raspberry Pi 5).

```sh
./rebalancium optimize data/downloads/BTCUSDC-1h-2025-01_2025-12.csv \
  --weights 20:80:5 --bands 0,0.1:7.5:0.1 \
  --steps 1,4,12,24,72,168,720 --threads 4 \
  --train-pct 70 --top 20 --rank excess --output optimization.csv
```

Grid axes accept comma-separated values and inclusive `start:end:step`
ranges. Weight and band units are percentage and percentage points,
respectively. A band of zero denotes periodic rebalancing. Steps count
CSV intervals rather than absolute time. The example explores 6,916
configurations. Use smaller grids for large minute-level datasets; the
search is exhaustive, with a limit of 100,000 candidates per run.

### Training and validation

The quote series is split chronologically by number of return intervals.
Training and validation share exactly one boundary quote, but no return
interval. Each segment starts independently with the same initial capital
and target allocation. The validation segment is not a continuation of
the training portfolio.

Only training data determines the ranking and which candidates are selected.
The top N candidates are then evaluated on the validation segment, and the
CSV preserves the training rank, regardless of validation performance.
This is one holdout split, not walk-forward analysis. Repeatedly altering
parameters based on the validation results can overfit that segment.

Ranking metrics (training only):

- `excess` (default): highest excess return versus the buy-and-hold
  portfolio with the same initial target weight, in percentage points.
- `return`: highest absolute cumulative portfolio return.
- `drawdown`: lowest sampled maximum drawdown.
- `trades`: fewest swaps; inactive candidates can rank first.

Ties are resolved by higher training final value, fewer trades, then
deterministic grid order. The output shows returns, excess returns,
drawdowns, trade counts and fees separately for each segment. Training and
validation periods may have different durations, so their cumulative returns
are not directly comparable as annualized rates.

A grid optimizes strategy parameters, not the market's fee schedule.
Pass capital, fee and cash yield as fixed assumptions for each experiment
(`--capital`, `--fee-bps`, `--fixed-fee`, `--cash-apy`). Run the same
grid under multiple scenarios to examine cost sensitivity.

### Walk-forward analysis

Walk-forward analysis repeatedly selects the highest-ranked candidate on
a rolling training window and evaluates it on the next, unseen test window.
Validation windows are consecutive and non-overlapping in return intervals.
Only historical training data determines the winner of each fold.

For an hourly 2025 dataset, use 90 days of training and 30 days of validation:

```sh
./rebalancium walkforward data/downloads/BTCUSDC-1h-2025-01_2025-12.csv \
  --train-window 2160 --test-window 720 \
  --weights 20:80:5 --bands 0,0.1:7.5:0.1,99 \
  --steps 1,4,12,24,72,168,720 --threads 4 --rank excess \
  --output walkforward.csv --summary robustness.csv
```

Window lengths count **return intervals**, not calendar time. Each complete
fold advances by the test window length; incomplete trailing intervals are
reported and excluded. An input dataset with 8,760 hourly quotes provides
8,759 return intervals, resulting in nine complete folds in this example.
The 99 pp band is a deliberately inactive candidate for the selected weight
range, so the grid can select buy-and-hold if active strategies are worse
in training. This is not a permanent guarantee against negative validation
excess. The grid and cost options are shared with the optimizer;
`--train-pct` and `--top` are not applicable (one winner per fold).

The main CSV gives the date boundaries, selected parameters and training
and validation metrics for every fold. The optional summary CSV gives
the share of validation folds with positive excess, ties and losses,
mean/median/worst/best excess, mean return, largest within-fold drawdown,
total simulated turnover event counts and fees, and parameter changes
and ranges. Excess is relative to each fold's buy-and-hold benchmark at
the selected starting weight. A tie means absolute excess at most 1e-9
percentage points. The rank criterion is applied only on the training data.

Each fold starts **a fresh portfolio** with the same initial capital and
its selected target allocation. The summaries describe independent tests,
not a continuous investment. Fees for forming positions and switching to
a different weight between folds are not included. Do not compound these
results into a live portfolio or interpret the worst within-fold drawdown
as a continuous maximum drawdown. For continuous equity accounting and switching costs, use the additional reports below.

Do not tune the grid repeatedly on these validation results and call it
out-of-sample; reserve a further untouched period for final evaluation.
Multiple folds from a single year remain limited evidence.

### Continuous walk-forward portfolio

Add one or more continuous report options to any walk-forward run:

```sh
./rebalancium walkforward data/downloads/BTCUSDC-1h-2025-01_2025-12.csv \
  --train-window 2160 --test-window 720 \
  --weights 20:80:5 --bands 0,0.1:7.5:0.1,99 \
  --steps 1,4,12,24,72,168,720 --threads 4 --rank excess \
  --output walkforward.csv --summary robustness.csv \
  --continuous continuous.csv --equity equity.csv --trades trades.csv
```

The independent fold report remains unchanged. Continuous accounting starts
at the first validation quote and ends at the last complete validation quote;
no capital is invested during the initial training period. Each winner is
selected from its preceding training window only. Its parameters are replayed
during the corresponding validation window, with no reset of capital,
risky units or accrued cash. The target selection still uses the configured
research capital per training candidate, rather than actual drifting NAV.

The continuous report compares five strategies:

- `walkforward`: selected allocation, band and checking interval.
- `allocation_only`: same schedule of selected target weights, but no
  within-window rebalancing. This isolates the incremental effect of the
  active rebalancing rules from target allocation changes.
- `buy_hold`: first selected allocation held throughout the test.
- `cash`: 100% cash, with the configured effective annual yield.
- `risky_asset`: 100% volatile asset.

Each begins at the same capital. Initial positions are assumed already
established at the first validation quote, without entry fees.
No liquidation fee is assessed at the last quote; final NAV is marked
to market. All trades, including target weight changes, pay the configured
fixed and proportional costs and honor the optional execution filters.

At a shared fold boundary, price movement and cash accrual occur first.
The old checking schedule is superseded by the newly selected strategy.
If its target weight changes, an immediate attempted rebalance to the new
target is made by both dynamic portfolios. A rejected trade leaves holdings
unchanged. If only band or frequency changes, no boundary trade is made;
the checking clock starts anew at the boundary. The last quote of the
final complete fold is eligible for a scheduled trade. The model executes
at observed closes, without latency or price impact, an optimistic assumption.

### Continuous report fields

- `continuous.csv`: cumulative return, elapsed-time CAGR, sampled global
  drawdown, annualized zero-risk-free Sharpe, executed trades, executed
  allocation changes, total notional and fees, final risky quantity and cash.
- `equity.csv`: one record per quote, with active target parameters,
  risky units and cash; marked-to-market equity of every strategy.
- `trades.csv`: chronological journal of successful active and allocation-only
  trades, including reason, side, quantity via notional/price, fees,
  post-trade holdings and NAV before/after. Rejected orders are not journaled.

Sharpe is mean arithmetic interval return divided by sample standard
deviation, scaled by the square root of intervals per 365.25-day year.
It is blank for irregularly spaced data, fewer than two returns, or
numerically negligible variance. CAGR is annualized over actual elapsed
seconds and can be misleading on short samples; non-finite CAGR is blank.
Cash yield uses the actual time between quotes. Drawdowns are measured at
the provided post-trade observations, not intraperiod highs and lows.

Generated reports are excluded from Git using the example filenames.
The model is research-only: quotes, fee assumptions and stablecoin parity
are approximations, not live execution.

### Cost-aware execution filters

Both the ordinary simulator and optimizer accept:

- `--min-trade N`: require at least N USD of swap notional.
- `--max-cost-bps N`: reject a trade if its total simulated fees divided
  by its notional exceed N basis points.

For example, require at least 5 USD per trade and a maximum relative trading
cost of 50 bps (0.5%):

```sh
./rebalancium data/btc_2025.csv --min-trade 5 --max-cost-bps 50
```

Filters are disabled by default, preserving the 0.2.0 accounting results.
They are execution gates, not a forecast of the economic benefit of a swap;
adaptive volatility thresholds and multi-period robustness analysis remain
future work.

## Accounting

Before a trade, B is the risky asset value, V the portfolio value, w the
target risky weight, f the proportional fee and g the fixed fee.
To reach w after fees, the notional exchanged is:

- Sell: (B - w*V + w*g)/(1 - w*f)
- Buy: (w*V - B - w*g)/(1 + w*f)

The simulator skips invalid trades, those requiring borrowing, or those that
would increase the allocation deviation. Fees are deducted from cash.
Values are calculated in double precision; this is not on-chain integer
accounting.

## Output metrics

- final_usd: final marked-to-market value.
- return_pct: cumulative return, not annualized.
- max_drawdown_pct: positive peak-to-trough loss measured at the supplied
  observations after any rebalancing.
- trades: number of swaps.
- turnover_usd: total notional exchanged.
- fees_usd: cumulative simulated transaction costs.

The sample results are provided in data/reference_results.csv.

## Limitations

The model assumes execution at observed prices. It excludes variable
slippage, MEV, latency, taxes, stablecoin depegs and protocol failures.
The supplied historical sample is too small to establish strategy robustness.
Backtest performance is not a forecast.

## Roadmap

1. Multi-market validation and execution latency/slippage models.
2. Trade journals, equity curves, and rolling volatility.
3. Adaptive rebalancing thresholds based on fees and volatility.
4. DEX execution and variable lending yield models.
5. Formal testing before any smart contract or wallet integration.
6. Research a separate yield-bearing treasury share, self-directed and
   automated strategies, and production security and regulatory gates as
   specified in [VISION.md](VISION.md).

## Development principles

English code, comments, documentation, interfaces and commit messages.
Minimal dependencies, reproducible research, energy efficiency,
self-custody, transparency, and decentralized execution.

See LICENSE for the BSD 3-Clause terms.


## Market regime experiments

The `regime` command compares predefined, untrained allocation rules on one
continuous portfolio per strategy. It is an experiment in trend following and
risk control, not a forecast or investment recommendation.

For hourly crypto data, the defaults are a 200-day SMA/EMA (4800 observations),
90-day momentum (2160 return intervals), 30-day volatility (720 return
intervals), daily checks (24 intervals), 80% risk-on and 20% risk-off targets.
The initial exposure is 55% and the fixed band is five percentage points.
These are illustrative parameters, not optimized or recommended values.
For non-hourly inputs, explicitly change the lookbacks and check frequency.

To compare with the 16-fold BTCUSDT walk-forward experiment:

```sh
DATA=data/downloads/BTCUSDT-1h-2021-01_2025-12.csv
./rebalancium regime "$DATA" \
  --start 2022-01-01T14:00:00Z --end 2025-12-11T15:00:00Z \
  --weight 55 --risk-on 80 --risk-off 20 \
  --lookback 4800 --momentum 2160 --vol-window 720 --step 24 \
  --target-vol 30 --band 5 \
  --output regime.csv --equity regime-equity.csv --trades regime-trades.csv
```

| Strategy | Rule |
|---|---|
| sma | Risk-on when price exceeds its trailing simple moving average; otherwise risk-off. |
| ema | Same rule with an exponential moving average (alpha = 2/(N+1), seeded at first quote). |
| momentum | Risk-on when the trailing price return is positive; otherwise risk-off. |
| trend_combo | Risk-on only when SMA and momentum both indicate an uptrend. |
| trend_vol | Combined trend target capped by target annual volatility / estimated annual asset volatility, without leverage. |
| fixed_band | Fixed initial target; rebalance on weight deviation at least the specified band. |
| buy_hold | Same initial allocation, no rebalancing. |
| cash | 100% cash. |
| risky_asset | 100% risky asset. |

All mixed accounts start with the same initial weight without entry fees.
The first check is the first quote after the evaluation start; subsequent
checks occur every `--step` observations. Indicators end at the preceding
close and trades execute at the current close; no future quote is used.
The fixed-band control uses the current observed weight and the current
close execution assumption, as in the original simulator. Directional
strategies trade only when their desired target changes relative to the
last successfully applied target. Rejected changes are retried at later
checks if still desired. The volatility rule additionally requires a target
change of at least `--band` pp relative to the last applied target; actual
exposure may drift. Its target-volatility input is **not** a hard limit on
realized portfolio volatility.

Volatility is the annualized root mean square of log returns (zero drift
assumption), using actual elapsed seconds across the trailing window:
sqrt(sum(log-return squared) * seconds-per-year / elapsed-seconds).
This handles gaps without interpolating prices, but a missing observation
still hides intragap price movement. The observation counts used for
SMA, EMA, momentum and scheduling are not elapsed calendar durations.
EMA uses all earlier input history. At least max(lookback, momentum,
vol-window)+1 quotes must precede the first evaluation trade; by default
the evaluation starts at index max(lookback, momentum, vol-window)+1.
Explicit start/end must match input timestamps and provide a nonempty
evaluation period. No liquidation fees are charged. Execution at observed
closes is a simplified model; liquidity, latency, spreads and market
impact are not separately modeled.

The CSV summary includes CAGR, sampled global maximum drawdown, Calmar
(CAGR / maximum drawdown, blank if zero), annualized Sharpe at zero risk-free
rate (blank for irregular sampling or zero variance), turnover and fees.
The equity report records observed signals only at check points and carries
desired targets forward between checks; targets are not actual holdings.
The journal records successful trades, with the signal timestamp, costs,
before/after NAV and target weight. The account cost options from other
commands are supported, including cash APY and transaction gates.

These rules may be compared with previous walk-forward results on matching
dates and costs. However, the dataset has already been inspected; this is
retrospective research, not an untouched out-of-sample test. Prefer later,
unseen periods and additional assets for independent validation.

## Regime robustness experiments

The Python standard-library driver `scripts/robustness.py` runs the existing
C++ regime engine on the same predefined parameter scenarios for every
supplied asset. It does not fit, rank, or select a winner.

The default `interactions` profile runs 68 unique scenarios per asset. The
`axes` profile runs 24: the unchanged 0.6.0 baseline and every single-axis
change. The interaction profile adds the remaining combinations for three
pairs (SMA/EMA lookback × momentum, risk-on × risk-off, check step × fee).
The baseline and one-axis points are shared, not counted again in pairs.
This is a local sensitivity design around the baseline, not a full
Cartesian product or an independent out-of-sample study.

| Axis | Tested values |
|---|---|
| SMA/EMA lookback (days) | 50, 100, 150, 200, 250, 300 |
| Momentum lookback (days) | 30, 60, 90, 120, 180 |
| Risk-on weight (%) | 60, 70, 80, 90 |
| Risk-off weight (%) | 0, 10, 20, 30, 40 |
| Check step (hours) | 4, 12, 24, 72 |
| Variable fee (bps) | 1, 5, 10, 30, 50 |

The initial mixed weight (55%), volatility window (30 days), target
volatility input (30%) and band (5 pp) remain fixed. Default capital is
1000 USD, fixed fee 0.10 USD, cash APY zero. The last three account settings
can be changed for the entire experiment. In the axes/interactions profiles only, volatility and band sensitivity
remain fixed; the driver evaluates all nine existing regime
strategies, even when a parameter does not affect a particular strategy.

First build the binary and run the BTC-only experiment:

```sh
make
python3 scripts/robustness.py \
  --asset BTC=data/downloads/BTCUSDT-1h-2021-01_2025-12.csv \
  --start 2022-01-01T14:00:00Z --end 2025-12-11T15:00:00Z \
  --profile interactions --jobs 4 --output-dir reports/btc
```

For cross-asset comparison, obtain the other hourly histories from the
existing downloader (network access required; archive availability varies):

```sh
for SYMBOL in ETHUSDT BNBUSDT SOLUSDT; do
  python3 scripts/fetch_prices.py --symbol "$SYMBOL" --interval 1h \
    --from 2021-01 --to 2025-12 --allow-gaps || break
done

python3 scripts/robustness.py \
  --asset BTC=data/downloads/BTCUSDT-1h-2021-01_2025-12.csv \
  --asset ETH=data/downloads/ETHUSDT-1h-2021-01_2025-12.csv \
  --asset BNB=data/downloads/BNBUSDT-1h-2021-01_2025-12.csv \
  --asset SOL=data/downloads/SOLUSDT-1h-2021-01_2025-12.csv \
  --start 2022-01-01T14:00:00Z --end 2025-12-11T15:00:00Z \
  --jobs 4 --output-dir reports/multi-asset
```

Inputs must be hourly UTC close series; missing hours are accepted, but
lookbacks count observations, not calendar days. Every evaluation date
must be an exact quote in every asset, with at least 7201 preceding-index
warm-up observations (start index >= 7201 for the longest lookback).
If a date is missing, choose a common close with sufficient prior data.
A missing archive or failed simulation aborts the experiment, rather than
dropping it from the reported sample. Check progress on stderr.
The parallel processes use bounded workers, and report order is deterministic.
The underlying simulation still assumes close execution, zero borrowing,
and a simplified proportional plus fixed fee model.

Each output directory receives four CSV files:

- `detail.csv`: one row per scenario, asset and strategy, with parameter
  values, dates, fees, returns, drawdown, Calmar, and return differences
  against same-asset buy-and-hold and full risky-asset controls.
- `scenarios.csv`: one row per scenario and strategy, aggregating across
  assets; useful for checking parameter neighborhoods.
- `overview.csv`: one row per asset/strategy plus an ALL/strategy group
  (all asset-scenario observations). Includes wins against both controls,
  lower drawdown, joint wins over buy-and-hold with lower drawdown,
  median returns and Calmar, worst excess and drawdown, and median costs.
- `joint.csv`: counts complete scenarios beating the same controls on every
  asset simultaneously, including the cash control and joint drawdown criteria.

Counts use strict differences beyond 1e-8 percentage points. Undefined
Calmar/CAGR/Sortino/recovery values remain blank and are excluded from their medians only.
Other observations are retained. The rows are in experimental order,
not performance order. Reports replace same-named prior outputs only
after all simulations succeed; the driver rejects output aliases of
inputs and the executable.

```sh
column -t -s ',' reports/btc/overview.csv
awk -F, 'NR==1 || $1=="baseline"' reports/btc/scenarios.csv | column -t -s ','
```

Do not interpret the win counts as independent-trial probabilities:
the scenarios overlap, assets may be correlated, and parameters unrelated
to a strategy can produce repeated metrics. The ALL group weights every
asset/scenario observation equally, not by liquidity or market size.
It is not a portfolio backtest. The asset set and dates are retrospective;
changing costs, comparing assets, and checking parameter neighborhoods
give descriptive robustness evidence, not proof of future profitability.
Reserve separate, previously unexamined dates for future confirmation.


## Volatility management and risk diagnostics

The 0.8.0 regime report appends five sampled portfolio measurements without
changing the trading rules or existing summary fields:

- `realized_vol_pct`: annualized centered log-return volatility.
  For consecutive sampled NAVs, let r be the log return, dt elapsed seconds,
  T total elapsed seconds and mu = sum(r)/T. The estimate is
  sqrt(sum((r - mu*dt)^2) * seconds-per-year / T), expressed as percent.
  This is a population-style realized variation estimate, not the uncentered
  RMS asset-volatility signal used by the strategy.
- `sortino_rf0`: annualized arithmetic sum of interval returns divided by
  annualized RMS downside returns, using a zero minimum acceptable return:
  (sum(R) * seconds-per-year/T) /
  sqrt(sum(min(R,0)^2) * seconds-per-year/T).
  Blank when downside variation is effectively zero. This uses all
  intervals in the denominator, not only negative returns.
- `max_underwater_days`: longest elapsed time from a sampled high-water
  mark until the next sample regains it, or until evaluation ends if
  still underwater. Equal highs reset the peak timestamp.
- `max_drawdown_recovery_days`: elapsed days from the trough of the deepest
  sampled drawdown (first occurrence in case of a tie) to the next sample
  regaining its preceding peak. Blank if no drawdown or not yet recovered.
- `mean_risky_weight_pct`: time-weighted actual risky exposure using the
  previous sampled post-trade risky weight over each following interval.

These measurements include transaction fees and existing cash accrual.
They use actual elapsed seconds and do not synthesize missing prices.
Risk estimates and underwater durations are limited by observed closes;
gaps and intrabar losses are not observable. The older Sharpe calculation
still remains blank on irregularly spaced time series. Neither realized
volatility nor the target input is a guaranteed future risk limit.

### Volatility profile

`--profile volatility` runs 81 scenarios per asset, including the baseline,
one-axis variations, and three local pair grids (volatility window × target,
target × band, capital scale × check interval). It retains default
directional parameters and the 10 bps fee assumption.

| Axis | Tested values |
|---|---|
| Volatility window (observation days) | 7, 14, 30, 60, 90 |
| Target annual volatility (%) | 10, 15, 20, 25, 30, 40, 50, 60 |
| Band (percentage points) | 1, 2, 5, 10 |
| Check interval (observations) | 4, 12, 24, 72 |
| Capital multiplier | 0.1, 1, 10, 100 |
| Cash APY offset (percentage points) | 0, 2, 4 |

For the default base capital of 1000 USD, this evaluates 100, 1000, 10000
and 100000 USD. Cash APY offsets are added to the base `--cash-apy`
(default zero). The same constant assumed APY applies to all cash holdings,
including the 100% cash benchmark. These are modeling assumptions, not
promised yields. Changing the capital also changes the relative fixed fee.
The band controls both the volatility rule's target change threshold and
the fixed-band control. The new profile does not vary directional weights,
lookbacks or fees simultaneously with these axes.

```sh
python3 scripts/robustness.py \
  --asset BTC=data/downloads/BTCUSDT-1h-2021-01_2025-12.csv \
  --asset ETH=data/downloads/ETHUSDT-1h-2021-01_2025-12.csv \
  --asset BNB=data/downloads/BNBUSDT-1h-2021-01_2025-12.csv \
  --asset SOL=data/downloads/SOLUSDT-1h-2021-01_2025-12.csv \
  --start 2022-01-01T14:00:00Z --end 2025-12-11T15:00:00Z \
  --profile volatility --jobs 4 --output-dir reports/volatility

column -t -s ',' reports/volatility/joint.csv
awk -F, 'NR==1 || $1=="ALL"' reports/volatility/overview.csv | column -t -s ','
```

The joint report counts each complete scenario once for a strategy. For
example, `all_beat_hold_and_cash_and_lower_drawdown` requires strictly
higher returns than both the mixed hold and cash benchmark and strictly
lower drawdown than mixed hold, on every supplied asset using exactly the
same scenario. No scenario is selected or discarded. A joint pass rate
does not measure statistical significance or portfolio diversification.
The detail and scenario reports preserve actual capital and APY;
aggregated overview fields say "mixed" if they differ across observations.
Compare percentage metrics or fee percentage of capital when sizes vary.
Recovery medians omit unrecovered/no-drawdown observations; the number
of recovered deepest drawdowns is reported separately. Longest underwater
days includes unfinished periods.

### Frozen-rule evaluation

The new `--profile baseline` runs exactly one fixed 0.6.0 configuration
per asset without a parameter sweep. Use it with later dates and a CSV
containing enough preceding observations for indicator warm-up, ideally
previously unexamined evaluation prices. Keep the same account assumptions
as the original experiment. The evaluation starts with fresh portfolios;
it is not a continuation of the earlier research portfolio.
No future data is used for individual trading signals, but the research
design was developed using the 2021–2025 history, so running an additional
profile on those dates is not out-of-sample validation.


## Shared-cash multi-asset portfolio and defensive exits

The `portfolio` command simulates several spot assets inside each single
portfolio with **one shared cash balance**. It accepts 2–12 labelled price
CSVs. Every strategy starts with fresh capital, not one capital amount
per asset. Assets are sorted by label for deterministic execution.
The engine intersects exact UTC timestamps across every input; it reports
unmatched closes and never forward-fills. Evaluation start/end must be
common closes with sufficient prior common observations for the signal
windows. Missing closes lengthen observation-based schedules and may hide
intermediate prices and trading opportunities.

### Strategies

All mixed portfolios start with 55% total risky exposure split equally
across the assets and 45% cash unless `--weight` is set. Initial funding
and terminal holdings have no entry/liquidation charge (as in earlier
research commands). All strategies then mark holdings to market using
observed price ratios, with constant modeled cash APY and fees.

| Strategy | Rule |
|---|---|
| trend_vol | Each bullish sleeve targets risk-on / N; each bearish sleeve targets risk-off / N, with a portfolio volatility cap. |
| cash_exit | Same bullish targets, but a bearish sleeve targets zero. If all assets are bearish, the target is entirely cash. |
| breadth_exit | Same zero-bearish rule, plus market breadth gate: close all risky sleeves when bullish participation falls below the threshold; reopen only after the specified number of consecutive qualifying checks. |
| fixed_band | Equal risky sleeves within a fixed overall risky target, rebalanced by per-asset deviation. |
| buy_hold | Equal initial risky sleeves and cash; no further trades. |
| cash | 100% modeled cash. |
| risky_asset | Equal initial risky sleeves summing to 100%; no further trades. |
| gated_band | Entire equal-weight risky basket targets risk-on exposure when the breadth gate is open, otherwise cash; no volatility cap. |
| adaptive_band | Entire equal-weight basket targets cash, risk-off or risk-on exposure according to confirmed market breadth; no volatility cap. |
| adaptive_vol | Same three-regime basket, with covariance-based volatility scaling. |

N is the number of assets. A bullish signal requires both price above its
trailing SMA and positive trailing momentum. Signals, breadth and covariance
use only the preceding common close and earlier data. The next observed
close is the simulated execution price. A 24-observation step checks at
the first quote after evaluation start and every 24 common quotes thereafter.
The breadth gate starts open with the common initial allocation, closes
immediately on a failing check, and otherwise remains closed until
`--confirm` consecutive checks meet `--min-breadth`. A failed qualifying
sequence resets the counter. Default minimum breadth is 50%, reentry
confirmation is two checks. A threshold of 100% requires all assets bullish.
Unallocated budgets remain cash; no redistribution of bearish sleeve
budgets to bullish assets in the original per-asset strategies. No leverage
or short selling.

### Adaptive participation (0.10.0)

The three new strategies separate the decision to hold a diversified
risky basket from per-asset trend filtering. Default adaptive target
budgets are:

| Bullish breadth | Desired regime | Total risky target |
|---|---|---|
| Below 50% | cash | 0% |
| At least 50% but below 75% | risk_off | 20% |
| At least 75% | risk_on | 80% |

The lower and upper thresholds are `--min-breadth` and
`--risk-on-breadth`. The latter defaults to the greater of 75% and the
lower threshold. With four assets, the defaults mean two bullish assets
for partial exposure and at least three for full risk-on exposure.
The two confirmation counters count consecutive checks satisfying each
threshold independently. A reduction is immediate on a check; an
increase requires `--confirm` qualifying checks. Recovery can go
directly from cash to risk-on if the upper threshold is confirmed.
If the upper threshold is not yet confirmed, the lower one can permit
partial exposure first. The initial regime is risk-on for a nonzero
initial weight (cash otherwise), and the first check reconciles targets
to the observed state. The first check and adaptive regime transitions
bypass the weight band, but not execution constraints.
Within each regime the basket targets equal weights, including assets
whose individual trend is bearish; only breadth determines its regime.
`adaptive_vol` additionally scales that budget down when forecast
volatility exceeds the target. These are experimental rules, not a
guaranteed capital floor.

### Portfolio volatility estimate and execution

On each check, compute the trailing annualized covariance matrix of
log-price increments, with a drift per elapsed second removed from each
asset (same centered time-normalized principle as portfolio risk metrics).
With weight vector w and covariance C, estimated annual volatility is
sqrt(w' C w). If it exceeds the target, scale every risky target by the
same factor target_vol / estimated_vol. The signal is based on the risky
assets only, treating cash as zero-volatility. This differs from the
single-asset regime command's uncentered RMS volatility estimator.
This is a soft target for the proposed weights, not a hard or guaranteed
limit on actual exposure, realized volatility or drawdown.

Rebalance when current actual per-asset portfolio weight differs from the
target by at least the specified band in percentage points. A zero target
with a positive holding or a positive target with a zero holding bypasses
the band. All sales take place before purchases, in label order; each leg
solves for its target against current total NAV net of that leg's fee.
Purchases cannot spend more than actual cash available; no borrowing.
Later fees and skipped/limited legs may leave actual weights different
from targets. Fixed fees apply per successful asset leg. Minimum notional
and maximum relative fee constraints are enforced; rejected legs are
counted and may be attempted again on subsequent checks. A defensive
exit is a zero **target**, not a guarantee of immediately reaching cash
when execution constraints, missing quotes or price movement intervene.
The simulated cash balance is not a claim that real stablecoins,
custodians, lending protocols or blockchain networks are risk-free.

### Example: four assets, one capital account

```sh
./rebalancium portfolio \
  --asset BTC=data/downloads/BTCUSDT-1h-2021-01_2026-11.csv \
  --asset ETH=data/downloads/ETHUSDT-1h-2021-01_2026-11.csv \
  --asset BNB=data/downloads/BNBUSDT-1h-2021-01_2026-11.csv \
  --asset SOL=data/downloads/SOLUSDT-1h-2021-01_2026-11.csv \
  --start 2026-01-01T00:00:00Z --end 2026-12-01T00:00:00Z \
  --capital 1000 --weight 55 --risk-on 80 --risk-off 20 \
  --lookback 4800 --momentum 2160 --vol-window 720 --step 24 \
  --target-vol 30 --band 5 --min-breadth 50 --confirm 2 \
  --output reports/portfolio-2026.csv
column -t -s ',' reports/portfolio-2026.csv
```

Create the output directory first if it does not exist. Optional reports:
`--equity FILE` records portfolio NAVs, cash balances, actual risky and
per-asset weights at every common close, plus signal timestamp, breadth,
gate and proposed target exposures and volatility on check quotes.
`--trades FILE` records every successful asset leg including the price,
real cash balance, fee and NAV before/after; `--correlations FILE` reports
centered annualized covariance (decimal-return units) and correlation on
each check, with undefined zero-variance correlations blank.

In addition to the prior risk measures, the summary reports actual
`full_cash_time_pct` (elapsed seconds spent with exactly zero risky holdings,
using the preceding observed post-trade state), `full_cash_exits` and
`full_cash_entries` (actual transitions, excluding initial funding),
and `rejected_legs`. The always-cash benchmark has 100% cash time and zero
exits/reentries. Neither rejected trades nor the cash target are counted
as successful full exits. The risk target does not prevent intrabar loss
or gap risk.

The rules were designed after viewing 2026 results, so neither the
2022–2025 nor the 2026 portfolio experiment is an independent validation
of this new research design. Use genuinely later, unexamined dates for
confirmation without parameter tuning. These are historical simulations,
not a transaction execution system.


### Participation and cross-window sensitivity

The summary adds `up_capture_pct` and `down_capture_pct`. For each
observed interval, classify the direction of the 100%-risky buy-and-hold
basket by its NAV change. For each direction independently, divide the
sum of the strategy's net log NAV returns in those intervals by the
sum of the benchmark's log NAV returns in the same intervals and
multiply by 100. Flat benchmark intervals are excluded. Fees and cash
yield are included in strategy returns. The risky benchmark captures
100% in each observed direction; a value of 50% captures half the
corresponding benchmark log return. Negative down capture indicates
net gains during falling intervals. A missing direction is reported
as blank. These are interval-conditional measures, not compounded
returns or predictions. The equity report also includes the adaptive
regime and new target exposure/forecast-volatility columns on checks.

Run a predetermined 35-scenario sensitivity study over four named
historical windows (140 simulator invocations, 1,400 strategy-window
observations). Use `--profile baseline` for one scenario or
`--profile axes` for 17. The full profile includes selected pairwise
interactions (lower breadth/confirmation and risk-on budget/volatility
target); it does not search the full Cartesian product or select a
winner. All scenarios use a 55% initial risky weight, a 20% risk-off
budget, 200-day SMA, 90-day momentum, 30-day covariance window, daily
checks and 5 pp per-asset band, based on hourly common observations.
The baseline models 10 bps plus $0.10 per successful leg, zero cash APY,
and $1,000 initial capital. Sensitivity scenarios include cash APYs of
2% and 4% (hypothetical yields, not risk-free rates).

```sh
python3 scripts/portfolio_study.py \
  --asset BTC=data/downloads/BTCUSDT-1h-2021-01_2026-11.csv \
  --asset ETH=data/downloads/ETHUSDT-1h-2021-01_2026-11.csv \
  --asset BNB=data/downloads/BNBUSDT-1h-2021-01_2026-11.csv \
  --asset SOL=data/downloads/SOLUSDT-1h-2021-01_2026-11.csv \
  --window bear2022=2022-01-01T14:00:00Z,2023-01-01T00:00:00Z \
  --window bull2023_24=2023-01-01T00:00:00Z,2025-01-01T00:00:00Z \
  --window year2025=2025-01-01T00:00:00Z,2025-12-11T15:00:00Z \
  --window bear2026=2026-01-01T00:00:00Z,2026-12-01T00:00:00Z \
  --profile interactions --jobs 4 --output-dir reports/portfolio-study
```

All boundary timestamps must be exact common closes. Each window starts
a fresh portfolio and includes prior quotes for signal warm-up.
`detail.csv` contains absolute and relative results for each strategy,
scenario and window; `windows.csv` summarizes scenario sensitivity
within a window; `scenarios.csv` summarizes each scenario across windows.
Counts of strict outperformance and lower drawdown use a small numerical
tolerance, and cash comparisons always use the same modeled yield.
Medians across unequal-length windows are descriptive, not compounded
portfolio returns; scenarios and windows are not independent samples.
The selected historical periods have already informed development.
Do not treat them as independent out-of-sample validation or use them
as proof of future profitability. Freeze rules before evaluation on
unexamined data.

## Hysteresis and trend strength (0.11.0)

The opt-in `--controllers 1` portfolio experiment adds four strategies.
The default command and the earlier study profiles still return their
original ten strategies and previous CSV schema.

All four controllers **start entirely in cash**, with counters reset at
the evaluation boundary. Their first signal uses the evaluation start
close; the first possible execution is the next common close. There is
no fictional initial risky allocation and all subsequent purchases incur
the usual modeled fees. The ten original strategies retain the previous
initialization and behavior, so new results are not silently substituted
for historical controls.

| Strategy | Rule |
|---|---|
| adaptive_vol_cash | Existing adaptive_vol rules, with initial cash and a closed adaptive state. |
| hysteresis_vol | Open/closed breadth gate, fixed risk-on exposure budget when open, ordinary volatility cap. |
| strength_vol | Same hysteresis gate, strength-proportional risky budget, ordinary volatility cap. |
| strength_adaptive | Same strength-proportional budget, and strength-proportional volatility cap. |

The three hysteresis strategies share a causal gate, initially closed:

- While closed, open after `--entry-confirm` consecutive checks with
  breadth **at least** `--entry-breadth`.
- While open, close after `--exit-confirm` consecutive checks with
  breadth **at most** `--exit-breadth`.
- Otherwise retain the current state; a nonqualifying check resets the
  pending confirmation count. Entry must be strictly above exit.

Defaults are 75% entry, 50% exit, five entry checks and one exit check.
With four assets, breadth is discrete: 75% entry and 50% exit leave no
intermediate observed breadth. To allow continued holding at two bullish
assets, test a 25% exit threshold instead. Confirmations count observed
checks, not fixed elapsed days. A delay on exit can increase losses.

For each asset, calculate from the previous common close:

    gap = min(price / SMA - 1, price / lagged_price - 1)
    strength_i = clamp(gap / strong_trend, 0, 1)
    strength = mean(strength_i for all assets)

The momentum lag is the existing momentum window. Non-bullish assets
contribute zero. The strength threshold defaults to 20% (both gaps must
be at least 20% for an individual asset to score one). This is a bounded
heuristic, not a probability or fitted forecast. When the gate is open,
the two strength strategies target an equal-weight basket with total
budget risk_off + (risk_on - risk_off) * strength. The adaptive cap is
target_vol + (strong_vol - target_vol) * strength (default 30–50%).
When closed, the risky target is zero. The existing covariance scaling
and trade band still apply. The first check and gate transitions bypass
the band, but not execution constraints. The cap remains a soft
forecast target, not a guaranteed limit on realized risk.

The extra check-only equity fields are `cash_start_regime` (0 cash,
1 risk-off, 2 risk-on), `hysteresis_open`, `trend_strength_pct`,
`adaptive_vol_cap_pct`, and the four controllers' proposed exposures and
forecast volatility. Holdings, fees and realized risk are recorded as
before. A closed gate is a target, not proof of successful execution.

### Controller sensitivity study

Use the existing script with `--profile controller-baseline` for one
configuration or `--profile controllers` for 35 predefined configurations.
The latter explores entry breadth (50, 75, 100%), exit breadth (0, 25,
50%), entry confirmations (1, 3, 5, 7), exit confirmations (1, 2, 3),
full-strength gap (5, 10, 20, 40%), strong volatility cap (30, 40, 50,
60%), and risk-on budget (80, 100%). It varies one axis at a time and
selected interactions: entry/exit thresholds, exit threshold/entry
confirmation, and strength gap/strong volatility cap. Invalid threshold
pairs and duplicate parameter sets are excluded.

The original adaptive comparator uses 75% lower and upper breadth and
five confirmations, matching the prior research candidate; the
cash-start comparator differs only by its initialization. The ordinary
volatility cap remains 30%, risk-off budget 20%, zero cash yield, 55%
legacy initial risky weight, and the same signal windows, daily checks,
fees and capital as the previous portfolio study.

```sh
python3 scripts/portfolio_study.py \
  --asset BTC=data/downloads/BTCUSDT-1h-2021-01_2026-11.csv \
  --asset ETH=data/downloads/ETHUSDT-1h-2021-01_2026-11.csv \
  --asset BNB=data/downloads/BNBUSDT-1h-2021-01_2026-11.csv \
  --asset SOL=data/downloads/SOLUSDT-1h-2021-01_2026-11.csv \
  --window bear2022=2022-01-01T14:00:00Z,2023-01-01T00:00:00Z \
  --window bull2023_24=2023-01-01T00:00:00Z,2025-01-01T00:00:00Z \
  --window year2025=2025-01-01T00:00:00Z,2025-12-11T15:00:00Z \
  --window bear2026=2026-01-01T00:00:00Z,2026-12-01T00:00:00Z \
  --profile controllers --jobs 4 --output-dir reports/controllers
```

This produces 140 simulator runs and 1,960 strategy-window observations.
Compare the baseline rows first, then assess sensitivity. The four
windows have already informed development; their results are research
diagnostics, not independent validation. Some parameter combinations
are behaviorally identical for discrete breadth or for strategies that
do not use those parameters. Counts do not establish probabilities.

## Market observatory and exposure controls (0.12.0)

The portfolio command now distinguishes tradable assets (`--asset`) from
additional observation-only series (`--observe`). The signal universe is
the union of both sets by default (`--signal-universe all`); use
`--signal-universe held` to calculate market signals solely from the
tradable set while retaining the same aligned calendar. A total of 2–12
tradable assets and at most 12 series in all are supported. Names and
input files must remain unique across both sets.

All series are aligned to the exact common closes, including observers
in held-only mode. Thus both treatments exclude the same missing closes.
Observations are never forward-filled. The warm-up and trade scheduling
remain observation-based. Adding a series may change the common calendar
relative to an older run; compare paired results, not unmatched runs.

Global breadth and trend strength use the selected signal universe.
Individual tradable sleeve signals still use the corresponding tradable
asset's price. Covariance, proposed positions, trade journal, NAV,
fees and the full-risk benchmark use **only tradable assets**.
Observation-only series can never be bought or sold. Extra equity
diagnostics identify held-only breadth and all-series breadth at each
decision. The earlier default portfolio output, strategies and studies
are retained when the new options are not used.

### Exposure controls

Enable `--benchmarks 1` to append eight controls:

- `hold_10`, `hold_20`, `hold_30`, `hold_40`: buy-and-hold with
  the stated initial risky allocation, split equally among tradable assets.
- `band_10`, `band_20`, `band_30`, `band_40`: the same initial
  allocations and fixed risk targets, with the existing per-asset band,
  check cadence and execution fees.

These are not constant realized exposures; weights drift between trades.
Like the existing passive benchmarks, initial holdings are funded without
an entry fee, whereas the cash-start controllers pay fees on entry.
The 5 pp band is applied per asset, including for low allocations.
Cash carries the same modeled yield as the simulated controller. None
of these benchmarks constitutes a claim of a risk-free real investment.

### Paired observatory study

Run the new `observatory` profile using at least one observer. Seven
predefined controller designs are run in both held-only and all-series
signal modes: baseline, one entry confirmation, 25% exit threshold,
25% exit with one entry confirmation, 100% entry, 50% entry with 25%
exit, and two exit confirmations. All other settings are inherited from
the controller baseline. This yields 14 configurations, 56 simulator
runs over four evaluation windows, and 1,232 strategy observations
(22 strategies per run). This is a fixed research design, not an
optimization.

Start with the four time series already used in the previous studies,
holding BTC and ETH and treating BNB and SOL as additional sensors:

```sh
python3 scripts/portfolio_study.py \
  --asset BTC=data/downloads/BTCUSDT-1h-2021-01_2026-11.csv \
  --asset ETH=data/downloads/ETHUSDT-1h-2021-01_2026-11.csv \
  --observe BNB=data/downloads/BNBUSDT-1h-2021-01_2026-11.csv \
  --observe SOL=data/downloads/SOLUSDT-1h-2021-01_2026-11.csv \
  --window bear2022=2022-01-01T14:00:00Z,2023-01-01T00:00:00Z \
  --window bull2023_24=2023-01-01T00:00:00Z,2025-01-01T00:00:00Z \
  --window year2025=2025-01-01T00:00:00Z,2025-12-11T15:00:00Z \
  --window bear2026=2026-01-01T00:00:00Z,2026-12-01T00:00:00Z \
  --profile observatory --jobs 4 --output-dir reports/observatory
```

Besides the usual three reports, the profile generates:

- `paired.csv`: same-design, same-window and same-held-basket difference
  between held-only and all-series signals. Positive return delta favors
  the larger signal universe; negative drawdown delta indicates reduced
  drawdown. Independent controls must agree exactly in both treatments.
- `matched.csv`: for each cash-start controller and each control family
  (buy-hold and band), the nearest mean realized risky exposure among
  the four low-exposure controls and cash, with return and drawdown
  differences and the actual remaining exposure gap.

Nearest-exposure matching is an **ex-post diagnostic**, not a tradable
selection rule or exact risk match: different exposures through time,
volatility, fees and path dependence still matter. A large exposure gap
makes the comparison weak. The existing `buy_hold` and `fixed_band`
rows remain the 55% initial-exposure comparators. A later study with
more observations can be run by passing additional `--observe` inputs,
provided sufficient history exists at every boundary. Asset selection
and historical windows are retrospective and correlated; neither the
paired nor exposure-matched comparison is independent future validation.

## Signal quality, calibrated passive controls and sensor ablation (0.13.0)

The `signal_quality.py` study measures controller behavior against
numerically calibrated buy-and-hold controls and against reduced sensor
sets. It does not choose a trading strategy or fit a prediction model.

The optional repeatable engine argument `--exclude-signal NAME` removes
an active sensor from global breadth and strength calculations. Its
prices remain in the common-calendar intersection, and held assets
remain tradable. Individual held-asset trend signals and held-asset
covariance are unchanged. Invalid, duplicate or inactive exclusions
and exclusion of every sensor are rejected. The `--diagnostics FILE`
option (requires controllers) records compact cash/risky benchmark NAVs,
controller NAVs, actual nonzero holding flags, cumulative fees and trade
counts at every observed close. All previous commands remain available.

For each window, the study runs all sensors, held-only signals, and
one-at-a-time removal of each sensor, including held assets. The two
held assets and every extra observer remain aligned in each treatment.
With 12 series this is 14 modes per window, 56 simulator runs over four
windows and 224 cash-start controller observations. All modes use the
same predeclared controller settings (75% entry, 50% exit, five entry
confirmations, one exit confirmation, ordinary 30% volatility cap,
20% strong trend, 50% upper cap). The usual 80/20 risk budgets, 24-close
checks, 200-day SMA, 90-day momentum, 30-day covariance and modeled
fees apply. The 75% threshold becomes a different integer quorum when
sensor count changes; an ablation measures the combined effect of
sensor removal and altered quorum, not an isolated causal contribution.

### Calibrated passive comparisons

For each common window, form the buy-and-hold basket from the C++ cash
and full-risk benchmark NAV series. For initial risky fraction w:

    passive_NAV(t,w) = (1-w)*cash_NAV(t) + w*risky_NAV(t)
    passive_risky_weight(t,w) = w*risky_NAV(t)/passive_NAV(t,w)

The initial allocation is fee-free, as for the original passive
benchmarks. Compute elapsed-time-weighted exposure (preceding weight),
centered annualized log-return volatility (same formula as C++), and
sampled peak-to-trough drawdown. Evaluate 201 initial weights from
0% to 100% in 0.5 pp steps (`--grid-intervals 200`), then refine near the
closest grid point by interpolation and recompute its metrics on the
actual NAV series. Independently match each controller's mean exposure,
realized volatility and drawdown. The signed residual and flag for
targets outside the sampled grid range are reported; volatility and
drawdown are not assumed monotonic. This is a grid approximation, not
an exact global optimization. Matching three metrics separately does
not match them simultaneously, and the chosen passive weight uses
future observations. It is an **ex-post diagnostic**, not a tradable
selection rule or evidence of predictive skill.

### Actual holding cycles

A cycle starts on a zero-to-positive risky holding transition and ends
when actual holdings return to zero. A nonclosed cycle is marked at the
last observed close and excluded from closed-cycle win/loss counts.
Returns use NAV at the close preceding entry (before entry fees)
and at exit, including execution fees, price moves and cash accrual.
Compare against the cash benchmark over exactly those boundaries.
A closed cycle with negative relative-to-cash return is classified
as losing; this is a proxy for unsuccessful entries, not a literal
ground-truth false-signal label. Fees and trades are measured by
differences of cumulative counters. Entry/exit duration uses actual
elapsed seconds between execution closes.

### Running the experiment

Use the same four inputs as before for a quick first study, and optionally
add eight more observation-only series for the 12-sensor experiment.
Additional histories must cover warm-up and all evaluation boundaries.
Never fill missing candles artificially; the exact shared calendar may
shrink when more inputs are supplied. Do not compare two studies with
different calendars as though they were paired.

```sh
python3 scripts/signal_quality.py \
  --asset BTC=data/downloads/BTCUSDT-1h-2021-01_2026-11.csv \
  --asset ETH=data/downloads/ETHUSDT-1h-2021-01_2026-11.csv \
  --observe BNB=data/downloads/BNBUSDT-1h-2021-01_2026-11.csv \
  --observe SOL=data/downloads/SOLUSDT-1h-2021-01_2026-11.csv \
  --window bear2022=2022-01-01T14:00:00Z,2023-01-01T00:00:00Z \
  --window bull2023_24=2023-01-01T00:00:00Z,2025-01-01T00:00:00Z \
  --window year2025=2025-01-01T00:00:00Z,2025-12-11T15:00:00Z \
  --window bear2026=2026-01-01T00:00:00Z,2026-12-01T00:00:00Z \
  --jobs 4 --output-dir reports/signal-quality
```

Outputs: `detail.csv` (controller statistics), `calibrated.csv`
(three distinct matched controls), `cycles.csv` (one row per actual
cycle), `cycle_summary.csv` (closed-cycle statistics), and
`sensor_contribution.csv` (all minus reduced-mode returns and
drawdowns). Positive sensor return contribution favors the full
observatory; negative drawdown contribution indicates lower drawdown
with the full observatory. The previous historical windows and asset
choices remain retrospective; these results require later unexamined
validation.

## Signal processing and continuous evaluation (0.14.0)

This release preserves the existing strategy engine and adds two causal
filter options to the portfolio command:

- `--ma sma|ema`: use the existing simple moving average or an
  exponential moving average with alpha = 2/(lookback+1), seeded at
  the first common quote.
- `--momentum-filter N`: use raw lagged simple return (N=1), or an
  exponential filter with alpha = 2/(N+1), seeded at the first valid
  momentum observation. Both filters advance on common observations,
  not wall-clock intervals.

Signals still use the previous common close. Both moving-average
and momentum conditions must be positive for a bullish signal.
Filtered momentum also feeds trend strength when enabled. The
volatility cap and execution model are unchanged. The EMA is not
guaranteed to provide better or earlier decisions in every market.

With `--controllers 1`, the optional pair `--entry-quorum N` and
`--exit-quorum N` specifies **absolute** bullish sensor counts for
hysteresis. Entry is inclusive at or above the entry count, exit is
inclusive at or below the exit count, and confirmation counts remain
unchanged. Both absolute counts must be supplied, with
0 <= exit < entry <= active sensors. This affects the hysteresis
controllers only, not the original adaptive breadth rule.

### Continuous signal-processing study

`scripts/signal_processing.py` runs the cash-start hysteresis
controller on fixed, predeclared configurations. Two tradable series
and 2–10 observation-only series are required. Observer input order
determines the nested universes: held assets only, add the first
observer, add the first two, then all available sensors. With 12
series these have 2, 3, 4 and 12 active sensors. All series stay in
the common calendar in all treatments. Four filter combinations are
compared in each universe:

| Moving average | Momentum |
|---|---|
| SMA | Raw |
| EMA | Raw |
| SMA | EMA, 168 common observations |
| EMA | EMA, 168 common observations |

The fixed reference parameters are the prior 200-day lookback,
90-day momentum, 30-day covariance, 24-close checks, 75% entry and
50% exit breadth, five entry confirmations, one exit confirmation,
80% risk-on budget and 30% target volatility. Initial capital is
$1,000, zero cash APY, 10 bps plus $0.10 per successful leg.

Additionally, remove each sensor individually from the full
SMA/raw universe with both proportional and fixed absolute quorums.
With 12 sensors, the full and fixed-quorum ablated experiments use
9 bullish votes for entry and at most 6 for exit. The proportional
11-sensor experiment uses 9 and 5, respectively. Fixed counts do not
make ablation a causal attribution: fewer sensors still changes
possible combinations and effective proportions. These are matched
sensitivity diagnostics.

There are 40 continuous paths for twelve series: 16 filter candidates
and 24 ablations. None is reset between evaluation boundaries.
`continuous.csv` includes a 20% initial-risk passive comparator and
a descriptive volatility-matched passive return, calibrated as in
0.13.0; `segments.csv` partitions the same actual paths into intervals.
The passive comparator also remains continuous. Its boundary NAV is
used for each subperiod; it is not refilled or rebalanced.

`walkforward.csv` selects a filter candidate by the preceding segment's
return minus maximum drawdown (percentage points), then evaluates the
same candidate's already-running path in the next segment. No ablation
participates in selection. It is a chronological selection **diagnostic**,
not the return of a switchable portfolio: no costs or holdings migration
between candidate paths are modeled. Never compound those selected
subperiod returns as though they belonged to one executable portfolio.
Even the chronological test dates have informed previous research;
independent future validation remains necessary.

`quorum.csv` compares proportional and fixed-quorum ablations against the
same full continuous path; `quorum_effect_pp` is fixed minus proportional
return for the reduced observation set.

Example (all inputs must already be downloaded):

```sh
python3 scripts/signal_processing.py \
  --asset BTC=data/downloads/BTCUSDT-1h-2021-01_2026-11.csv \
  --asset ETH=data/downloads/ETHUSDT-1h-2021-01_2026-11.csv \
  --observe BNB=data/downloads/BNBUSDT-1h-2021-01_2026-11.csv \
  --observe SOL=data/downloads/SOLUSDT-1h-2021-01_2026-11.csv \
  --observe XRP=data/downloads/XRPUSDT-1h-2021-01_2026-11.csv \
  --observe ADA=data/downloads/ADAUSDT-1h-2021-01_2026-11.csv \
  --observe DOGE=data/downloads/DOGEUSDT-1h-2021-01_2026-11.csv \
  --observe AVAX=data/downloads/AVAXUSDT-1h-2021-01_2026-11.csv \
  --observe LINK=data/downloads/LINKUSDT-1h-2021-01_2026-11.csv \
  --observe DOT=data/downloads/DOTUSDT-1h-2021-01_2026-11.csv \
  --observe LTC=data/downloads/LTCUSDT-1h-2021-01_2026-11.csv \
  --observe UNI=data/downloads/UNIUSDT-1h-2021-01_2026-11.csv \
  --boundary 2022-01-01T14:00:00Z \
  --boundary 2023-01-01T00:00:00Z \
  --boundary 2024-01-01T00:00:00Z \
  --boundary 2025-01-01T00:00:00Z \
  --boundary 2026-01-01T00:00:00Z \
  --boundary 2026-12-01T00:00:00Z \
  --jobs 4 --output-dir reports/signal-processing
```

All boundary timestamps must match exact common closes. The script
checks that the benchmark series and the common calendar are identical
across treatments and reconciles the continuous metrics against the
C++ simulator. It prints no recommendation for real execution.


## Capital protection (0.15.0)

The optional `portfolio --controllers 1 --protection 1` experiment
adds four cash-start overlays on the existing hysteresis controller.
They use the **previous** sampled NAV V and high-water mark H to
limit the total risky allocation B proposed by the market controller:

| Overlay | Target risky allocation |
|---|---|
| capital_floor | min(B, m * max(0, 1 - F0 / V)) |
| trailing_floor | min(B, m * max(0, 1 - f * H / V)) |
| drawdown_control | B * clamp(1 - (1 - V/H) / D, 0, 1) |
| recovery_control | drawdown target, with increases limited to r per check |

F0 is f times initial capital. Defaults: f=90%, m=3, D=15% and
r=5 percentage points. Options: `--floor`, `--floor-multiplier`,
`--drawdown-limit`, `--recovery-increment`. Each overlay tracks its
own NAV and peak. Recovery limits the target increase, not necessarily
the actual executed exposure. Reductions when the overlay binds bypass
the normal weight band, but all trade rejection conditions still apply.
Execution remains at the next common close, with the original fee model.
The target can differ from actual holdings due to price moves, bands,
fees and rejected legs.

These are not guarantees or stop-loss orders. Price gaps, delayed checks,
slippage and fees may cause breaches. If NAV falls below a floor or the
drawdown cap reaches zero, the controller can remain indefinitely in
cash (especially at zero cash yield). The trailing floor ratchets upward;
no artificial high-water reset is applied.

Two additional controls, periodic_20 and periodic_40, start with 20%
or 40% total risky exposure and rebalance on each 30th scheduled check
(approximately monthly for hourly quotes and a 24-close step).
They use the same fees and sell-before-buy execution, no deviation band,
and no fee for initial holdings, as with existing passive benchmarks.

### Continuous protection study

`scripts/capital_protection.py` compares the three previously selected
filter configurations. Supply two held assets and 2–10 observers; the
first two observers define the four-sensor universe. Extra observers
remain in the shared calendar but are excluded from the market signal.
Use the same inputs and boundaries as the signal processing study to
preserve comparability.

The script runs three configurations (2-sensor SMA smoothed, 4-sensor
SMA raw, 4-sensor EMA raw) with the unmodified hysteresis baseline,
four protection overlays and two periodic controls. It writes 21
continuous observations and their segments, comparing return and drawdown
with the same configuration's unprotected controller; it also reports
ex-post volatility-matched buy-and-hold, sampled floor breaches and
maximum sampled shortfall. No return or protection threshold is optimized.
These parameters are illustrative research choices. The selection of
configurations and historical periods is retrospective; independent
validation remains necessary.

### Execution architecture research

The proposed long-term treasury and optional execution modes are described
in [VISION.md](VISION.md); they do not change the current offline boundaries.

Rebalancium is an offline decision engine, not a custody or settlement
protocol. The Reserve Index DTF project
(https://github.com/reserve-protocol/reserve-index-dtf) is a useful
reference for separating target basket constraints from onchain execution.
In its Folio contract, the manager starts a rebalance, a launcher can
open auctions subject to constraints, and unrestricted opening is
available subject to timing rules. Bidding settles swaps subject to
auction constraints and settings. This is separate from selecting target
allocations. No Reserve source code is incorporated here, and this
preliminary inspection is not a security or license audit. Future
integration would require independent contract, permission, failure-mode,
gas, quote, and slippage review; no live orders are implemented.


## Robustness, micro portfolios and execution stress (0.16.0)

`scripts/stress_study.py` compares the four-sensor SMA/raw strategy
and two protection overlays with 20% and 40% periodic allocations
and cash. The first two observers are active alongside the two held
assets; any additional observers preserve the common calendar only.

The study uses predeclared scenarios, not a Cartesian optimization:

- Micro portfolios: initial capital 10, 50, 100, 1,000, 10,000,
  100,000 USD; fixed costs of 0, 0.001, 0.01 and 0.10 USD per leg.
  At 10, 50 and 100 USD also compare a 100-bps purchase cost ceiling
  for 0.01 and 0.10 USD fixed fees. The proportional cost is 10 bps.
- Trailing floor: 80%, 85%, 90%, 95% crossed with multipliers
  1, 2, 3 and 5. Drawdown limit: 5%, 10%, 15%, 20%.
- Proportional fee sensitivity: 1, 25 and 50 bps against 10 bps.
- Check every 1, 4, 12 or 24 aligned observations. Scale entry
  confirmation counts to 120 observations (five checks at step 24);
  exit is one check. The periodic controls retain 720 observations
  between checks (not a calendar month).
- Additional execution delay of 1, 4 or 24 observations at step 24.
- For each explicit `--shock-at DATE`, separately apply a 20% or
  40% permanent common price-level drop to every aligned series
  starting at that exact observation. Subsequent relative returns
  are unchanged. No altered history before the shock.

The default reference is 1,000 USD, 10 bps + 0.10 USD per leg,
24-observation checks, no additional delay, floor 90%, multiplier 3,
drawdown limit 15%, no cash yield. `--profile micro|stress|all`
selects the scenarios. With two shock dates, all runs 64 scenarios
and emits 384 strategy observations (six strategies per scenario).
The micro profile alone runs 31 scenarios including the reference.
Reports include dollar profit, drawdown, exposure, cash time,
successful and rejected legs, fee burden relative to initial capital,
and excess returns against the periodic benchmarks in the same case.
The trailing-floor-breached flag simply tests actual sampled maximum
drawdown against the case's floor percentage; it is not an intrabar
guarantee. These are historical sensitivity tests, not independent
out-of-sample validation.

### New execution options

`--execution-delay N` (0 to step) freezes target weights and decision
flags at the normal check, then executes after N additional common
closes; it retains the original signal date in the journal. Orders
are processed in chronological order, unexecuted orders at the end
are discarded. Trade sizing, bands, fees and rejections use actual
holdings at execution; the delayed target can be stale. With delay
zero, previous behavior is preserved. `--periodic-checks N` defaults
to 30 and controls the frequency of the periodic protection controls.

`--buy-max-cost-bps N` applies a fee-to-notional ceiling only to buys.
A rejected purchase remains unfilled; cash may earn no return. Sales
are not blocked by this new guard, although existing constraints,
market prices and insufficient funds can still prevent an exit.
This is not a full estimate of real onchain costs.

`--shock-at DATE --shock-pct P` is a synthetic stress fixture, not a
prediction. Prices after the shock are rescaled; no liquidity drought,
MEV, token depeg or independent execution slippage is modelled.

Historical quotes are USD stablecoin pairs: a 10 USD simulation is a
small-capital proxy for 10 EUR, not a currency-converted result. No
network fee quote, custody fee, initial deposit/redemption cost,
token precision, tax, or minimum real DEX order is modelled here;
the existing initial passive holdings remain fee-free in the model.
A real micro portfolio must additionally account for all those costs.
Pooling or batching execution could reduce per-investor costs, but
is not implemented or assumed by the simulation.

Example:

```sh
python3 scripts/stress_study.py \
  --asset BTC=data/downloads/BTCUSDT-1h-2021-01_2026-11.csv \
  --asset ETH=data/downloads/ETHUSDT-1h-2021-01_2026-11.csv \
  --observe BNB=data/downloads/BNBUSDT-1h-2021-01_2026-11.csv \
  --observe SOL=data/downloads/SOLUSDT-1h-2021-01_2026-11.csv \
  --start 2022-01-01T14:00:00Z --end 2026-12-01T00:00:00Z \
  --shock-at 2024-01-01T00:00:00Z --shock-at 2025-01-01T00:00:00Z \
  --jobs 4 --profile all --output-dir reports/stress
```

Include the same ten observers as the previous capital protection
study to preserve exactly the earlier aligned calendar.


## Frozen strategy qualification and offline paper replay (0.17.0)

`scripts/qualify_strategies.py` freezes four profiles selected retrospectively
from the 0.16.0 study. They are research candidates, not recommended
investment products or capital guarantees.

| Profile | Controller | Parameters | Sampled drawdown budget |
|---|---|---|---|
| conservative | trailing_floor | floor 95%, multiplier 3 | 5% |
| defensive | trailing_floor | floor 90%, multiplier 3 | 10% |
| balanced | drawdown_control | limit 15% | 15% |
| growth | trailing_floor | floor 80%, multiplier 5 | 20% |

All use the same four-sensor SMA/raw market signal, daily checks,
five entry confirmations, one exit confirmation, 75/50 breadth,
200-day SMA, 90-day momentum, 30-day covariance, 30% volatility cap,
80% maximum signal allocation and 5 pp trading band. The two held
assets and first two observers are active; further observers only
preserve the aligned calendar. No parameters are re-ranked or tuned.

Qualification tests (all continuous except the explicitly fresh-start cohorts):

- Baseline 1,000 USD, 10 bps + 0.10 USD per leg, no cash yield.
- Higher cost (50 bps) and an additional 24 observation delay together.
- Every 90 elapsed days after the evaluation start (configurable
  with `--shock-days`), at the first available common close, a 20%
  drop, a 40% drop, and a 40% drop combined with higher costs and
  delay. Each shock is a separate full path, not a series of crashes
  inflicted on the same path. No prices are inspected to choose dates.
- Fresh cash-start cohorts every 180 days, with an approximately
  365-day horizon (first common closes at or after planned boundaries),
  to examine results for investors starting at different times.
  These overlap and are not independent.
- Micro capital: 10, 50, 100, 250, 500, 1,000 USD, with 0.001,
  0.01 and 0.10 USD fixed costs per leg, and 10 bps proportional cost.

`summary.csv` gives stress counts, positive returns, budget breaches,
worst and median results, longest underwater duration and unrecovered
worst drawdowns. `results.csv` includes each individual scenario and
matched periodic 20/40% return comparisons (not risk-equalized).
`milestones.csv` reports sampled first crossings of +5/+10/+20%
relative to initial capital, whether each gain is retained at the
end, and return at the first common close at or after 30, 90, 180,
365 and 730 days. Empty means unavailable or not reached, not zero.
`cohorts.csv` and `cohort_summary.csv` are written when complete
one-year cohorts exist. `minimums.csv` records the smallest tested
capital with positive net return, at least one successful leg and
no sampled budget breach, and separately the smallest tested capital
for which every larger tested capital also meets those conditions.
This is a historical feasibility screen, not proof of minimum viable
capital in production. No purchase guard is assumed in this study.

`profiles.csv` describes the frozen signal rules. `manifest.csv` hashes
the executable and each input series; the script rejects changes
detected between the initial and final hash. Input files should be
immutable during evaluation. All previous historical periods were
used in our research; none is genuinely unseen validation.

### Paper replay

`--mode paper` runs only the four frozen profiles, without shocks
or optimization, with user-supplied evaluation start and end and
optional `--capital`, `--fee-bps`, `--fixed-fee`. It writes
`paper_equity.csv` at each common close and `paper_trades.csv` with
simulated executions. Default output is `reports/paper`, separate
from qualification. Keep the start date, parameters, inputs and
executable fixed; when additional hourly closes are appended,
extend only the end date. Each run deterministically replays from
the same initial cash balance rather than restarting at the latest
date. This is offline paper trading: it does not fetch prices, send
orders or persist live exchange state. For a genuine forward test,
record the rules and start date before observing later data and do
not revise them after seeing the results.

## Individual paper sessions (0.18.0)

The first prospective individual-account workflow uses the four qualified
research policies without further parameter fitting. All start with cash and
share the same BTC/ETH allocation and BTC/ETH/BNB/SOL market observatory:
200-day SMA, 90-day momentum, 30-day covariance, a 75% entry signal (five
daily checks), 50% exit signal (one check), 80% maximum risky sleeve,
30% indicative volatility cap and 5 percentage-point per-asset band.
The historical research profiles and risk budgets are **not guarantees**.

| Profile | Protection method | Indicative risk budget |
| --- | --- | --- |
| conservative | 95% trailing floor, multiplier 3 | 5% |
| defensive | 90% trailing floor, multiplier 3 | 10% |
| balanced | exposure reduction as drawdown approaches 15% | 15% |
| growth | 80% trailing floor, multiplier 5 | 20% |

Each account has an independent session directory. Initialize a new session
using public Binance hourly USDT spot closes (no API key), with 4,802
contiguous warm-up closes per sensor. Data are delivered through
[Binance public market data REST](https://developers.binance.com/en/docs/products/spot/rest-api);
the reference prices are not executable DEX quotes. USDT is modelled as USD.
Only settled hourly closes (at least 60 seconds old) are accepted.
No previous historical positions are imported; initial simulated capital
is cash at the most recent settled close. The first possible simulated
fill is at the next close, and decisions occur every 24 hourly intervals
relative to the session start.

```sh
python3 scripts/paper_session.py --session reports/paper-personal init \
    --profile defensive --capital 100 --fee-bps 10 --fixed-fee 0.01
python3 scripts/paper_session.py --session reports/paper-personal update
python3 scripts/paper_session.py --session reports/paper-personal status
```

Run `update` every five minutes (e.g. cron, with absolute paths and the working
directory set to the repository). Multiple polls within the same settled
hour do not duplicate fills. Use an accurate UTC system clock and retain the
session directory on persistent local storage. Do not retry continuously
on rate limits; the next scheduled poll is sufficient.

```sh
*/5 * * * * cd /home/USER/dev/rebalancium.com && python3 scripts/paper_session.py --session reports/paper-personal update >> reports/paper-personal/poll.log 2>&1
```

An explicit change request is timestamped using the exchange clock. It
takes effect at the first scheduled signal at or after the request
(not immediately and never retrospectively). The account retains its
cash, holdings, fees, original capital and high-water mark; all subsequent
risk calculations use this same continuous history. A profile change
may increase or decrease exposure and may incur costs.

```sh
python3 scripts/paper_session.py --session reports/paper-personal set-profile balanced
```

### Data failure policy

- No fabricated prices, no forward filling: a timeout, invalid close, missing
  hour, excessive clock drift or incompatible engine halts the update.
- The previous accepted state and report are kept. Check `status.json` and
  `status` for last accepted close, staleness and errors.
- On recovery, require complete data for the entire gap. Indicators and
  marks are reconstructed, but missed fills are suppressed for the individual
  account. Even the latest close cannot be used for a simulated fill if it
  is more than ten minutes old at the end of data acquisition. Normal
  checks resume on the original schedule; a missed exit may therefore
  leave the simulated account exposed. There is no automatic liquidation
  on a missing quote and no guaranteed stop-loss.
- Paper transactions are modelled at the reference close, with configured
  fees, not at a verified live executable quote. No actual order is sent.
  Summary benchmark paths are friction-model comparisons and do not have
  the individual's outage restrictions.
- Session updates use a local advisory lock, append-only accepted market
  observations, deterministic replay, previous-report prefix validation,
  and atomic replacement of the state pointer. Do not manually edit the
  session JSON. A hash pins the executable; after rebuilding a different
  version, create a new session rather than silently changing the experiment.
  Back up session data. A crash may leave an unreferenced snapshot; only
  the report referenced by state.json is committed.
- Single data provider in this version. No fallback, cross-exchange quote
  consensus, blockchain execution, stablecoin depeg or actual liquidity
  model yet. Network availability is not a security guarantee.

### Reports and productive cash

`status` identifies the current report directory and shows the active
and requested profile, last close, age, summary and skipped hours.
The committed snapshot includes:
- `equity.csv`: individual NAV, cash, holdings weights, target allocation,
  forecast volatility, breadth, execution skip flag and active profile.
- `trades.csv`: individual simulated legs, fees and target weights.
- `summary.csv`: simulated account and control results.
- `manifest.json`: source, engine hash, settings, profile change requests,
  skipped ranges and report hashes.

The initial cash model earns zero by default. To explore productive cash,
initialize separate prospective paper sessions with identical settings and
a hypothetical fixed `--cash-apy 2` or `--cash-apy 4`. Yield compounds by
elapsed time, including in the cash benchmark. This is a scenario input,
not measured lending APY or an actual deposit. A live yield series,
protocol fees, depeg and withdrawal availability need separate validation.

## Market data reliability (0.19.0)

This release adds an independent **shadow monitor**, not a new portfolio
algorithm. The C++ engine and 0.18.0 paper session code remain unchanged.
Do not clean/rebuild/replace the pinned executable of a running paper
session unless the resulting SHA-256 is identical. Existing sessions
continue to use Binance alone; the monitor never modifies their state or
feeds them alternative candles. Production integration requires separately
qualified data-source transitions to avoid artificial returns or signal
changes.

The monitor compares settled hourly spot USDT closing prices for BTC,
ETH, BNB and SOL from three independent venue APIs:
[Binance](https://github.com/binance/binance-spot-api-docs/blob/master/faqs/market_data_only.md),
[Bybit](https://bybit-exchange.github.io/docs/v5/market/kline) and
[OKX](https://www.okx.com/docs-v5/en/).
The public endpoints require no credentials. Each venue clock must be
within two minutes of local UTC and the target close must have settled
for 60 seconds. A missing, malformed, duplicate or unconfirmed candle
is not substituted with a different hour. Requests use bounded timeouts,
and venues are queried in parallel. Regional endpoint accessibility and
symbol availability must be verified on the deployment machine.

The default hypothesis is a maximum symmetric price deviation of 50
basis points (0.5%) for **each** asset. This is a configurable engineering
threshold, not an empirically validated execution tolerance.
All four asset prices must come from the same complete venue;
no mixed-venue portfolio reference is published. The policy is:

| State | Condition | Reference |
| --- | --- | --- |
| healthy | All three complete venues pairwise agree | Binance |
| degraded | Unique complete agreeing pair includes Binance | Binance |
| fallback | Unique complete agreeing pair excludes Binance | Bybit |
| halted | Fewer than two complete venues agree, ambiguous pair agreement, or hour/clock changed during poll | None |

A repeated finalized candle that changes is marked as revised and that
venue is excluded for the hour. The raw observed prices and errors
remain recorded; a later return to the original price does not erase
the revision. Cross-venue agreement does not prove that the underlying
prices are correct: correlated sources, stablecoin depegs, liquidity,
market fragmentation and venue-specific outages remain possible.
There is no trading or wallet access, nor automatic liquidation.

```sh
python3 scripts/market_health.py poll
python3 scripts/market_health.py status
python3 scripts/market_health.py summary
python3 scripts/market_health.py events --limit 20
python3 scripts/market_health.py history --limit 10
```

The SQLite database defaults to `reports/market-health/health.sqlite3`.
It stores every poll, each provider's raw closing price strings and
errors, deviations, selected reference, policy and state transitions.
A lock prevents concurrent poll writers. Use `--db PATH` before the
subcommand to start a separate experiment, for example to compare
`poll --max-deviation-bps 25`. The policy is pinned per database.
The status command marks the last observation stale if its settled hour
is no longer current, the last poll is older than 15 minutes or the
local clock moved backwards. A stale historical reference is not usable now.
Polling failures return nonzero when no unambiguous reference exists.

Coverage reports count distinct observed hours and hours with a usable
reference at least once, relative to elapsed settled hours from the
first observation. Missing hours are not backfilled, and the counts
are not a continuous uptime SLA or evidence of trading availability.
Poll states and provider states are also counted separately.
A filesystem/database failure cannot be recorded in that same database;
the process exits nonzero and the cron log is the external record.

After a successful manual poll, schedule an independent task every
five minutes (replace USER with the local account name):

```sh
2-59/5 * * * * cd /home/USER/dev/rebalancium.com && python3 scripts/market_health.py poll >> reports/market-health/poll.log 2>&1
```

The two-minute offset avoids polling simultaneously with the existing
paper sessions and gives the exchanges time to finalize each hourly
close. Do not delete the database while polling. Back up the SQLite
database consistently (SQLite backup API or stopped monitor with its
sidecar files); rotate the cron log if it becomes large.

### Forward validation milestones

Keep the original paper sessions running with their frozen engine and
recorded profile requests. Review technical health at 7 and 30 days,
then prospective allocation, net returns, drawdowns and transaction costs
at 3, 6 and 12 months. A year is a review checkpoint, not a proof of
profitability. Keep monitoring beyond one year where possible and
do not select new rules retrospectively from the same forward history.
Profile changes are part of the individual account experiment; a
controlled comparison of cash yield requires otherwise identical profiles.

## Local portfolio observatory (0.20.0)

The web dashboard reads the two default prospective paper sessions
(`reports/paper-personal`, `reports/paper-productive`) and the independent
market monitor (`reports/market-health/health.sqlite3`). It has no trading
or profile-change endpoints and never runs the portfolio engine or polls
exchanges itself. The existing cron jobs continue unmodified.

```sh
python3 scripts/dashboard.py
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765) on the same host.
To access it from another computer, keep the dashboard running on the Pi
and open a separate SSH tunnel from your workstation:

```sh
ssh -N -L 8765:127.0.0.1:8765 USER@RASPBERRY_PI
```

Open the same localhost URL in the workstation browser. The service is
bound to IPv4 loopback by default, with a fixed route allowlist and
Host validation. No authentication is implemented; do not expose this
prototype on the public Internet, via an unauthenticated reverse proxy,
or on a shared untrusted host. The SSH tunnel uses the same local and
remote port; a different port requires changing the server port as well.
Stop the dashboard with Ctrl+C; stopping it does not stop cron or the
paper experiments.

### Trusted LAN access (0.20.1)

For direct access from a trusted private network, explicitly opt in to an
IPv4 listening address and a DNS Host name without a port:

```sh
python3 scripts/dashboard.py --listen 0.0.0.0 --allow-host trixie.local
```

Open `http://trixie.local:8765`. Local mDNS or DNS name resolution must
already work. Where possible, bind the specific private IPv4 address
instead of `0.0.0.0` (which listens on all IPv4 interfaces).
Repeat `--allow-host` to allow another name or address. This is Host
validation, not client authentication or an IP access control. HTTP
is unencrypted; any reachable client supplying the allowed Host
can read configured reports. Do not forward the port to the Internet
or expose it on an untrusted network; use your host firewall to restrict
access as needed. Loopback and SSH tunnel access remain the default.

Optional configuration:

```sh
python3 scripts/dashboard.py --port 8765 \
    --session reports/paper-personal \
    --session reports/paper-productive \
    --market-db reports/market-health/health.sqlite3
```

The standard-library HTTP server serves only the four bundled static
assets and a JSON view of configured reports. The bundled Rebalancium
SVG mark (mint `#52D8B0` and dark blue `#00008B`) doubles as the favicon.
No npm, framework, CDN,
database server, credentials or outside browser requests are required.
The dashboard refreshes every 30 seconds; existing collected prices
are not live quotes. The account selector and chart range can be
changed without modifying a session.

- Portfolio value and net return from the committed snapshot; initial
  cash state is displayed as such before the first report exists.
- Cash, BTC and ETH allocations, active/requested profile, fees, drawdown,
  and skipped close hours. Cash APY is explicitly hypothetical.
- Recent signal decisions (breadth, gate, volatility forecast, risk target,
  and skip indicator) and separately the actual simulated trade legs.
  A scheduled check does not imply a fill.
- Provider prices, pairwise deviations, clock/response measurements,
  hour coverage, and market state transitions. Shadow-monitor references
  do not control portfolio execution.
- Decision watch (0.22.0): show the latest completed paper decision
  and only the simulated trade legs matching its signal and fill timestamp.
  Distinguish cash waiting, no trade, skipped execution and paper trades.
  A paper event is labelled recent only within the configured 600-second
  fill age and with fresh, ready session data. Stale or unreconciled
  observations are not current decisions; the shadow monitor stays separate.
  Reconstruct the frozen daily hysteresis confirmation count from committed
  decisions and cross-check the gate. Derive per-asset 200-day SMA and
  90-day momentum from candles ending at the last evaluated signal; these
  diagnostic decimal calculations cannot change engine decisions.
  The next scheduled signal and fill check are a calendar, not a forecast.
  No real balances, current quotes, execution instructions or wallet
  access are provided; simulated trade amounts are not suitable for
  copying to a different account.
- Paper data comparison (0.21.0): per selected account, compare up to
  the last 168 committed hourly closes (excluding warm-up) against the
  latest shadow-monitor poll for the exact same close. The largest
  symmetric deviation across BTC, ETH, BNB and SOL is compared with
  the recorded monitor tolerance. Missing polls and halted consensus
  remain separate from divergence. Exact Decimal equality with the
  latest observed Binance four-asset vector is checked separately,
  even if Binance is revised or not selected. Coverage uses committed
  session closes, not the number of repeated polls.
- A timely reference counter indicates at least one usable monitor
  observation between 60 and 600 seconds after that close. The latest
  poll may subsequently halt or detect revisions. This is retrospective
  evidence, not proof the reference was available before a paper
  decision: the existing sessions have no per-candle ingestion time.
  The dashboard does not substitute data, change a profile, execute
  trades or govern fills. Neither paper nor monitor state is modified.
- Stale close, stale worker poll, missing or invalid snapshot, monitor
  unavailable and HTTP refresh failure are displayed explicitly.
  Older chart points are sampled (recent 168 hours kept intact), while
  metrics come from the full engine summary.

The reader checks the committed state pointer and report hashes, retries
a race with snapshot rotation, and queries the SQLite monitor using a
read-only connection. The dashboard does not read arbitrary filesystem
paths supplied by HTTP clients or expose raw warm-up data. Keep the
underlying reports private and backed up. This is a local observation
interface, not the public rebalancium.com website.

### Opt-in email alerts (0.23.0)

A separate local worker reports newly committed simulated position changes in
a chosen reference paper account, for manual review only. It never observes
or controls a Ledger or a real wallet. Set up a local sendmail-compatible mail
agent (for example Postfix or an authenticated msmtp relay) independently;
Rebalancium does not hold SMTP credentials or send mail until explicitly
invoked. The following example uses the existing personal paper account:

```sh
python3 scripts/paper_alerts.py --session reports/paper-personal \
    --alert-dir reports/alerts-ledger init \
    --to YOUR_ADDRESS@example.org --from SENDER@example.org

python3 scripts/paper_alerts.py --session reports/paper-personal \
    --alert-dir reports/alerts-ledger test

python3 scripts/paper_alerts.py --session reports/paper-personal \
    --alert-dir reports/alerts-ledger preview
```

Replace both addresses with valid mailboxes supported by your mail agent.
Initialization baselines existing trades without sending. The test command
submits one explicit test email; confirm actual delivery yourself. Preview
does not send or advance the cursor. Only after confirming the mail relay,
schedule the poll command separately from the other cron jobs:

```cron
*/5 * * * * cd /path/to/rebalancium.com && python3 scripts/paper_alerts.py --session reports/paper-personal --alert-dir reports/alerts-ledger poll >> reports/alerts-ledger/poll.log 2>&1
```

Use a separate initialized alert directory for each reference account.
The local cursor pins the session identity and verified trade prefix,
groups legs by signal and fill timestamp, and advances atomically after
successful local mail submission. A nonzero mail-agent exit preserves
the unsent checkpoint for retry. A crash or uncertain submission before
checkpointing may cause duplicate emails with the same stable Message-ID;
successful queue submission does not prove individual inbox delivery.
Delayed events are explicitly historical, even if received today.
Neither the paper engine nor the dashboard needs to send mail or run the
worker. Email includes simulated position information; use only a trusted
recipient and mail transport.

### Read-only self-custody observation (0.24.0)

Create a private local session, choose a profile, observe balances, and change
the profile preference without resetting the session:

```sh
python3 scripts/selfcustody.py --session reports/selfcustody-local init \
    --network base --address YOUR_EVM_ADDRESS --email YOUR_EMAIL --profile defensive
python3 scripts/selfcustody.py --session reports/selfcustody-local update
python3 scripts/selfcustody.py --session reports/selfcustody-local status
python3 scripts/selfcustody.py --session reports/selfcustody-local set-profile balanced
```

Profiles: conservative, defensive, balanced, growth. Networks: base, ethereum,
arbitrum. Base and Arbitrum have default public HTTPS RPCs; Ethereum requires
`REBALANCIUM_RPC_URL` in the local environment. The variable overrides the default
for any network; do not put credentials in the repository. The provider sees
the queried public address. The session directory must have mode 0700 and
should remain under the ignored reports/ directory. The email is a local
preference only; **no wallet emails are sent yet**. The requested profile is
recorded but no real-wallet strategy is connected. Existing paper accounts
and the frozen core remain unchanged.

Observe native gas ETH, native USDC and cbBTC quantities at one latest block.
Token identities follow [Circle's published contracts](https://developers.circle.com/stablecoins/usdc-contract-addresses)
and [Coinbase's cbBTC contract](https://www.coinbase.com/en-gb/blog/coinbase-wrapped-btc-cbbtc-is-now-live).
The program verifies chain ID, token decimals, block age and block hash
consistency. Latest blocks are not final; a later reorganization is possible.
A failed poll retains the last successful observation and marks the session
halted. This is a partial inventory, not the total wallet or an executable
valuation. USDC is a stablecoin, not a guaranteed risk-free asset.

To opt in to live wallet balance display, add
`--wallet-session reports/selfcustody-local` to the dashboard command.
No address or email is included in the dashboard API. Anyone with access to
the unauthenticated HTTP dashboard can see the displayed balances; keep it
on a trusted network, or use loopback only. No signing, spend approvals,
orders or fund transfers are implemented. Keep the hardware wallet offline
from this observation process.

### Configurable wallet assets (0.25.0)

New wallets select WBTC, WETH and native USDC by default. Native ETH is
designated as the operational gas asset, separate from the selected
investment assets. Existing wallets retain the legacy cbBTC/native ETH
preference until explicitly changed. No assets are automatically exchanged.

```sh
python3 scripts/selfcustody.py --session reports/selfcustody-local set-assets \
    --bitcoin-token WBTC --ethereum-token WETH
python3 scripts/selfcustody.py --session reports/selfcustody-local update
```

The same options are available on init. BTC choices: WBTC, cbBTC.
ETH choices: WETH, cbETH (staking derivative; not equivalent to ETH).
Native USDC is fixed as the reserve. Changes are timestamped, preserve 
the session and do not send transactions. All registered balances remain
visible even when not selected; a pre-upgrade snapshot is incomplete
until a new successful observation. Missing balances are not zeros.

The registry uses explicitly pinned contracts for Base, Ethereum and
Arbitrum. On Base WBTC refers to the [LayerZero representation](https://basescan.org/address/0x0555E30da8f98308EdB960aa94C0Db47230d2B9c);
the [older Base representation](https://basescan.org/token/0x1ceA84203673764244E05693e42E6Ace62bE9BA5)
is reported separately as WBTC-legacy, not selectable for future decisions.
Other reference contracts: [WBTC Ethereum](https://www.wbtc.network/transparency),
[WBTC Arbitrum](https://arbiscan.io/token/0x2f2a2543B76A4166549F7aaB2e75Bef0aefC5B0f),
[WETH](https://www.coinbase.com/price/weth),
[cbETH](https://www.coinbase.com/price/coinbase-wrapped-staked-eth).
These identities do not establish liquidity, safe redemption or execution
suitability. Validate actual quotes and bridge/custody risks before any
future manual or automatic trading feature. This 0.25.0 release did not
estimate gas budgets or activate real-wallet strategy or notifications.
Staking derivative valuation remains unimplemented; see the gas reserve
monitoring section for the newer independent gas worker.

### RPC resilience and diagnostics (0.25.1)

Base now prefers PublicNode (https://base-rpc.publicnode.com), with the
official Base RPC (https://mainnet.base.org) as fallback only when the
initial chain-ID request fails. Neither wallet address nor balances are
sent during that probe. Once a provider responds, the entire observation
uses that provider; a wrong chain ID or failure during balance reads
halts the update, preserving the previous snapshot. Explicit
REBALANCIUM_RPC_URL overrides disable automatic fallback. For example:

```sh
REBALANCIUM_RPC_URL=https://base-rpc.publicnode.com \
python3 scripts/selfcustody.py --session reports/selfcustody-local update
```

The dashboard shows provider, failed RPC stage and safe failure reason
(including HTTP status), never the raw URL, raw provider message or
credentials. The software remains read-only. Public RPCs are not
guaranteed to be available, correct or unrestricted.

### Material-change proposal notifications (0.25.2, demo only)

The future self-custody planner will produce proposed target allocations
and signed changes, without submitting orders. The notification journal
compares decisions with the **last successfully submitted notification**
rather than the last observation. Defaults: 50 basis points of allocation
(0.5 percentage point) and 50 cents of signed notional; a difference
strictly greater than either tolerance, a new/reversed trade direction,
a new context or an explicit cancellation of a previously notified
proposal triggers a new event. Quote timestamps alone do not trigger email.
Small changes accumulate against the last notified baseline.

This release provides a reusable comparison and persistent submission
module, but its CLI only accepts explicitly fictional demonstration
scenarios. No real wallet proposal generator, discrepancy reconciliation,
automatic expiry/cancellation monitor, or scheduled wallet notifications
are connected yet. Do not schedule demo commands in cron.

Use a separate private demo directory (not the paper alert cursor):

```sh
python3 scripts/proposal_alerts.py --session reports/selfcustody-local \
    --alert-dir reports/proposal-demo init --from YOUR_SENDER@example.org
python3 scripts/proposal_alerts.py --session reports/selfcustody-local \
    --alert-dir reports/proposal-demo demo first
python3 scripts/proposal_alerts.py --session reports/selfcustody-local \
    --alert-dir reports/proposal-demo demo first --send
```

The recipient is read from the local wallet configuration; no address,
position or real price is included in the test message. Repeat demo first,
then try demo noise, demo changed, and demo cancel, each with --send.
Expected: first submits, repeated first and noise do not submit, changed
and cancel each submit once. Without --send, preview never writes the
journal or submits mail. The status command reads the persistent journal.
An expired input is rejected; the demo has a ten-minute validity from
creation. Expiry alone is not yet a scheduled notification.

The journal is atomically saved before local mail submission, locked
against concurrent writers, and acknowledged only after successful
submission. A failed submission leaves a retryable event with the same
Message-ID while it is valid. A newer materially changed or expired event
supersedes a pending one. A crash or uncertain mail-agent submission
before acknowledgment can still cause duplicates or uncertain delivery;
this is not exactly-once delivery. Local mail-agent acceptance is not
proof of inbox receipt. The existing paper alert worker is unchanged.

### Native gas reserve monitoring (0.26.0)

The independent read-only gas worker uses the wallet's network and native ETH
balance. It never signs, sends or constructs a real transaction. Initialize
once, optionally enabling mail via the wallet's locally configured recipient:

```sh
python3 scripts/gas_reserve.py --session reports/selfcustody-ledger init \
    --from sender@example.com --operations 20 --safety 3 \
    --gas-units 300000 --tx-bytes 512
python3 scripts/gas_reserve.py --session reports/selfcustody-ledger update
python3 scripts/gas_reserve.py --session reports/selfcustody-ledger status
```

Use a real locally configured SMTP sender. Without `--from`, the worker only
observes. Schedule `update` every five minutes using the same private session
and RPC environment as wallet observation. A separate lock and atomic state
file `gas.json` avoid interfering with wallet polling. The dashboard exposes
only the monitoring projection, not the address or email configuration.
Use `configure --operations 10 --min-eth 0.0001` to change the planning
parameters without resetting the notification journal.

The required reserve is the greater of the configured minimum ETH (default
zero) and the configured transaction count times estimated transaction fee
times safety multiplier. Each operation represents one transaction, not one
rebalance: approvals and swaps can require separate transactions. All arithmetic
is in integer wei. Ethereum uses RPC gas price times configured gas units.
Base adds the GasPriceOracle L1 size-based estimate and operator fee.
Arbitrum adds the full gas estimate for a deterministic zero-value data-bearing
probe to the assumed execution gas because the estimate includes L1 posting
costs; this intentionally also counts the probe's intrinsic execution.
The model is a planning proxy, not a guaranteed bound or executable quote.
Gas price, data fees, route, actual calldata size, approvals, and network
conditions can differ. The gas price quote is current, not historically pinned
to the balance block. Wrapped ETH does not pay native gas.

A fresh insufficient observation sends one warning, and a fresh sufficient
observation after a notified shortage sends one recovery email. Repeated
observations of the same state do not send mail. A failed submission retains
its pending event and stable Message-ID for retry while the shortage remains.
A crash after local submission but before checkpointing can repeat the same
Message-ID; local mail acceptance is not proof of delivery. Stale or failed
RPC observations retain the prior estimate, show unavailable, and send no
gas-state email. The default Base fallback and custom RPC configuration
match wallet polling. Actual swap estimates and live allocation proposals
are not connected yet.

### Read-only wallet valuation and cash-flow reconciliation (0.27.0)

Initialize a local valuation journal once, then poll after the wallet observer:

```sh
python3 scripts/wallet_valuation.py --session reports/selfcustody-ledger init
python3 scripts/wallet_valuation.py --session reports/selfcustody-ledger update
python3 scripts/wallet_valuation.py --session reports/selfcustody-ledger status
```

The optional worker uses the existing wallet snapshot and USD marks from the
[DefiLlama current prices API](https://github.com/DefiLlama/api-docs/blob/main/llms-free.txt).
It requests all registered chain-specific token contracts and the native ETH
price, never a wallet address or balance. It does not substitute BTC for
wrapped BTC, ETH for cbETH, or a fixed dollar for USDC. Quotes must be positive
and no older than one hour (and confidence at least 0.5 when supplied).
Missing quotes for nonzero holdings prevent a complete valuation; zero holdings
do not require quotes. The single-source indicative marks are not execution
quotes. The observed inventory is limited to the registered tokens, excludes
unknown assets and DeFi positions, and is not an exhaustive wallet valuation.
Native ETH used for gas is included in inventory value but excluded from the
selected investment assets when a wrapped ETH token is selected.

The private SQLite journal stores one observation per new block, including
token quantities, price source timestamps, and valuation. Repeated polls of
the same block do not duplicate observations; missing marks can be retried
for that block. The dashboard reads without updating the journal. Run the
worker every five minutes, staggered after the wallet poll, for example:

```cron
1-59/5 * * * * cd /path/to/rebalancium.com && python3 scripts/wallet_valuation.py --session reports/selfcustody-ledger update >> reports/selfcustody-ledger/valuation.log 2>&1
```

#### Movements and external flows

The first observation is an inventory baseline, not a deposit. Subsequent
changes in registered balances are saved as inflow candidates, outflow
candidates, or mixed movements; their classification as external flows is
**not automatic**. A transfer, trade, network fee, yield, or multiple
transactions may look alike in net balances. Equal and opposite changes
between observations can be invisible. This version does not index transaction
receipts or internal transfers; observations are unfinalized. A detected
block regression or same-height replacement halts that observation, rather
than rewriting history. Earlier reorganizations are not independently detected.

List movement candidates:

```sh
python3 scripts/wallet_valuation.py --session reports/selfcustody-ledger movements
```

After reviewing your actual transactions, reconcile the detected observation
block with the external amount deposited and withdrawn in USD at the time of
the actual transfers (not the whole change in portfolio value). For example,
a verified deposit of USD 25 observed at fictional block 123:

```sh
python3 scripts/wallet_valuation.py --session reports/selfcustody-ledger reconcile \
    --block 123 --deposit-usd 25 --withdrawal-usd 0
```

Use zero for both amounts only after verifying that no external cash flow
occurred (e.g. internal swap or fee). Both positive amounts are allowed for
mixed external flows. An explicit `--replace` appends an audited correction
without deleting the original classification. Account for all registered
assets, including ETH deposits for gas. Amounts are user-confirmed; the tool
does not validate their accuracy against transactions.

The estimated net dollar gain is current complete inventory value minus the
first complete valuation, minus confirmed external deposits, plus confirmed
external withdrawals after that baseline. It is not tax profit, a percentage
return, a time-weighted return, or realized profit. The gain is withheld if
any post-baseline movement remains unreconciled or the price/balance state
is incomplete or stale. Movements before the first complete valuation are
outside the performance baseline. Price outages still preserve observed
balance changes. Stale wallet snapshots do not create new observations.

Use `history` for the full local JSON valuation history. The dashboard
shows recent marks and detected movements. No new email alerts, orders,
signing, live portfolio strategy, or transaction execution are enabled by
this worker.

### Self-custody workspace and transaction journal (0.28.0)

The observatory now has separate paper, self-custody and market workspaces.
Select **Self-custody** in the sidebar (or open `/#wallets`), then select a
wallet card. The workspace shows recent inventory values, allocation, registered
asset balances and marks, gas, capital accounting, detected balance changes,
and a filterable transaction journal. The chart is inventory value, not return;
missing observations interrupt the chart. The existing paper views remain
separate. Wallet controls remain read-only.

Initialize the independent private SQLite ledger after a complete valuation
baseline has been recorded:

```sh
python3 scripts/transaction_ledger.py --session reports/selfcustody-ledger init
python3 scripts/transaction_ledger.py --session reports/selfcustody-ledger update
python3 scripts/transaction_ledger.py --session reports/selfcustody-ledger status
```

The cursor starts after the first complete valuation block and catches up in
bounded batches (up to 2000 blocks in 0.30.0; see adaptive catch-up below).
Only blocks at or below the RPC's finalized head are scanned. The baseline
block itself is excluded because its balances already include its transactions.
If finality is behind the baseline, the worker waits. Scan failures retain
the prior cursor; verify RPC range limits and reduce the span if necessary.

```cron
* * * * * cd /path/to/rebalancium.com && python3 scripts/transaction_ledger.py --session reports/selfcustody-ledger update >> reports/selfcustody-ledger/transactions.log 2>&1
```

The worker queries standard ERC-20 Transfer logs for the registered contract
addresses and wallet topic in both directions. It deduplicates self-transfers,
validates receipts and block hashes for discovered transactions and stores
net quantities, individual transfer legs, transaction hashes and known receipt
fee components. It also includes direct top-level native value in discovered
transactions where applicable. Mixed positive and negative registered asset
deltas are exchange candidates, not proven swaps. Fees are separate from
the token deltas: receipt gas used times effective gas price, plus reported
Base L1 and explicit operator fee components when present, or Ethereum blob
fees when reported. Fee labels indicate the components included, not a
guaranteed complete cost across all chains.

The ledger is **not a full transaction indexer**. Native-only transfers,
internal ETH flows, approval-only or failed transactions, unknown tokens,
rebases and other activity without a registered Transfer log can be absent.
No trace API or explorer API key is required. A provider returning incomplete
logs for an undiscovered transaction cannot be detected by this worker.
The dashboard associates discovered transaction hashes with observed balance
movement block intervals and indicates finalized scan coverage. This is
evidence for manual reconciliation, not proof of external capital flow;
no automatic cash-flow confirmation is performed. Existing reconciliation
commands remain unchanged. The full local journal is available with `history`.

The wallet name, valuation and observed transaction hashes are visible to
any authorized client of the local observatory; hashes can indirectly reveal
public addresses. Do not expose the dashboard to the public internet.
No signing, orders, live strategy or new emails are enabled.

### Shadow portfolio advisor (0.29.0; capital accounting updated in 0.31.0)

The self-custody workspace can now display an **experimental indicative**
allocation for an individual wallet. It never uses the simulated account's
NAV, allocation or profile to size real-wallet targets. It uses the selected
wallet's own profile and observed selected-asset capital (USDC plus the
chosen Bitcoin and Ethereum tokens); native ETH is a separate gas reserve.

Initialize once, using an existing paper session and market monitor:

```sh
python3 scripts/portfolio_advisor.py --session reports/selfcustody-ledger init \
    --paper-session reports/paper-personal \
    --market-db reports/market-health/health.sqlite3
python3 scripts/portfolio_advisor.py --session reports/selfcustody-ledger update
python3 scripts/portfolio_advisor.py --session reports/selfcustody-ledger status
```

The advisor reads the paper session's checksummed committed report and
reconstructed four-sensor daily hysteresis gate. Both its signal close and
the most recent hourly close must agree with the corresponding market
monitor reference, with a timely usable poll recorded for each. The source
must be current and the completed signal must not have a skipped execution.
If the monitor was started after the first paper signal, the advisor can
remain blocked until a subsequent corroborated daily decision.

With the gate open, equal BTC/ETH exposure is capped at 80% and scaled down
to a 30% forecast annualized volatility target using 720 hourly log returns;
with the gate closed the risky target is zero. The advisor applies the
existing mathematical profile rules to actual selected wallet NAV and its
highest observed value since the first complete valuation: conservative
95% trailing floor with multiplier 3, defensive 90% with multiplier 3,
balanced linear exposure reduction over a 15% drawdown, growth 80%
trailing floor with multiplier 5. These are exposure limits, not guarantees
against loss. This Python shadow calculation is not the frozen C++ paper
execution engine or a validated live trading strategy. Wrapped token marks
may diverge from the underlying price; the market signal uses underlyings.

The observed peak uses sampled wallet values, not intraday highs. Since
0.31.0 the advisor uses the flow-adjusted, unitized reference described
below. Incomplete history, unselected holdings, changed selected universe
or unresolved significant/ambiguous flows suspend the advisor.
Do not mark an external flow as internal to bypass this safeguard.
Native ETH is never allocated to a trade.

Default planning guards: five percentage point allocation band, minimum
$5 per leg, assumed 30 bps non-gas swap friction, maximum 100 bps estimated
total friction per leg. Two transactions per leg at the gas worker's safety
multiplier are budgeted; local estimates are not actual executable quotes.
The advisor can abstain from small or expensive trades, including risk
reduction, so indicated targets may remain unmet. It checks the current gas
reserve and available USDC. The initial settings can be overridden at
initialization with `--band-bps`, `--min-leg-cents`, `--swap-cost-bps`
and `--max-cost-bps`. A proposal expires within ten minutes or by the next
scheduled decision; view the current local dashboard before considering any
action. It is not a transaction instruction.

Run after the other observation workers:

```cron
4-59/5 * * * * cd /path/to/rebalancium.com && python3 scripts/portfolio_advisor.py --session reports/selfcustody-ledger update >> reports/selfcustody-ledger/advisor.log 2>&1
```

Mail is disabled by default. After inspecting the shadow view, optionally
enable notifications using the existing local sendmail-compatible agent:

```sh
python3 scripts/portfolio_advisor.py --session reports/selfcustody-ledger enable-mail \
    --from sender@example.com
python3 scripts/portfolio_advisor.py --session reports/selfcustody-ledger update
```

The recipient is drawn from the existing private wallet configuration.
The first materially actionable shadow allocation, subsequent significant
changes (over 0.5 percentage point or $0.50, or a changed leg direction),
and withdrawals of prior proposals can trigger an email. Identical
proposals do not trigger repeated emails just because they were recomputed
or their expiry changed. The email may have expired by the time it is
read: consult the latest dashboard instead. Successful local agent
submission is not proof of delivery. A failed submission retains the pending
event for retry while valid; a crash between submission and saving its
acknowledgment can result in a duplicate with the same Message-ID.
Use `disable-mail` to stop these emails (re-enabling creates a new journal).
No private keys, swap router access, transaction construction, signing,
automatic yield deployment or execution is included. The frozen paper
engine remains unchanged.


### Adaptive transaction journal catch-up (0.30.0)

The journal now processes up to four contiguous finalized batches of up to
2000 blocks per invocation by default. Each completed batch and its cursor
are committed independently; a later RPC failure cannot erase earlier
progress. The worker stops when caught up, on an error, or when the soft
40-second time budget is reached between batches. An in-flight RPC batch
may take longer than the soft budget. The worker uses a nonblocking local
file lock so manual or cron invocations cannot scan concurrently.

Existing private databases and existing explicit `--span 2000` cron entries
remain compatible; no initialization or migration is required. Run once
per minute on Base so the journal can catch up faster than the chain grows.
For example (replace any old transaction journal cron entry):

```cron
* * * * * cd /path/to/rebalancium.com && python3 scripts/transaction_ledger.py --session reports/selfcustody-ledger update >> reports/selfcustody-ledger/transactions.log 2>&1
```

The optional outer `flock` used in earlier examples is still compatible.
`update --span 2000 --batches 4 --seconds 40` sets the default ceilings;
reduce limits for constrained RPC providers. A rejected log request
(generic JSON-RPC error or HTTP 413) halves the next range and defers the
retry by 120 seconds. After eight successful full reduced ranges it
increases toward the configured ceiling. HTTP 429, HTTP 503 and request
timeouts defer retries without shrinking the range. Other errors, including
chain or receipt integrity failures, stop the invocation without advancing
the failed range. The worker does not infer a provider-specific error
message or silently ignore missing logs.

The status and dashboard show backlog and coverage relative to the last
observed finalized head, current adaptive scan range, blocks advanced in
the last invocation, and any retry delay. During a failure the last known
finalized head is historical, not a fresh on-chain reference.
The journal remains a partial registered-ERC-20 indexer, does not classify
unsolicited deposits automatically, and cannot guarantee completeness of
provider log responses. Flow-adjusted capital protection and dust
reconciliation are covered in 0.31.0 below.


### Flow-adjusted capital and bounded microcredits (0.31.0)

Existing valuation, journal and advisor state are retained. The next normal
valuation update automatically tries to reconcile narrowly defined
microcredits; no new cron entry or initialization is needed. A side table
of selected-sleeve flow details is added lazily without modifying existing
reconciliation rows. The previous shadow profile reference based on the
unadjusted historical dollar peak is superseded.

The advisor now unitizes its selected asset sleeve (chosen Bitcoin/Ethereum
tokens and USDC, excluding native gas ETH). Start with unit price 1 and
units equal to the first complete selected NAV. At a later observation,
pre-flow value is selected NAV minus deposits into the sleeve plus
withdrawals from the sleeve. Divide by the previous unit count to obtain
unit price; issue or redeem units at that price. The sampled maximum unit
price multiplied by the current unit count is the dollar protection peak.
Withdrawal alone therefore does not cause a drawdown, and deposit alone
does not erase an existing drawdown. Selected return and drawdown use
unit prices. This assumes flows occur at observation time and uses
sampled marks, not exact trade-time valuations; it is an estimated
time-weighted return. Zero capital, incompatible assets, incomplete
history and unresolved significant/ambiguous flows remain blocked.
The full inventory's estimated dollar gain still uses confirmed external
deposits and withdrawals, not the unitized sleeve return.

For previously reconciled movements involving only selected assets, the
existing external flow amounts are reused. If both selected and other
assets changed, the operator must explicitly classify the sleeve flow
without silently assuming that every native ETH change was a fee.
For example, after checking the actual transaction, append a correction
for a previously reconciled USD 50 withdrawal of selected USDC accompanied
by a gas fee:

```sh
python3 scripts/wallet_valuation.py --session reports/selfcustody-ledger reconcile     --block 123 --deposit-usd 0 --withdrawal-usd 50     --selected-deposit-usd 0 --selected-withdrawal-usd 50 --replace
```

These amounts are verified by the operator, not inferred from gas balance
changes. Both selected arguments are required together when provided.
A transfer between the selected sleeve and the gas reserve can be a
selected-sleeve flow without being an external wallet flow.

The valuation worker automatically confirms a small USDC-only positive
balance change when the finalized journal covers the entire observation
interval and its discovered non-wallet-originated positive USDC transfer
legs exactly reconcile the observed quantity, with no other recorded
asset deltas or outbound/self transfer. It uses the observation's USDC
mark, not an assumed dollar peg. Hard defaults are at most USD 0.01 per
observation and USD 0.05 cumulative per UTC observation day. At most 200
candidates are confirmed per valuation update. Automatic classifications
are append-only, identify their source and retain transaction hash evidence.
The credit is a contribution for accounting purposes, not a proven yield
or proof of sender identity. This is based on registered logs and sampled
balances, not a complete native transaction trace or historical
confirmation of the unfinalized balance snapshot.

Recent USDC-only credits meeting the same monetary bounds can be provisionally
accounted for in the unitized reference before finalization when the healthy
journal is behind their observation block. This requires an available,
current journal cursor and a maximum one-hour observation age. Combined
provisional and confirmed automatic credits share the UTC-day cap.
Provisional credits are never recorded as confirmed, never counted as
confirmed wallet P&L, and remain excluded from new risk sizing and
purchase funding. A covered observation with no matching journal evidence,
an older unconfirmed observation, a mixed native/other-token movement,
an outflow or a cap breach requires manual review. Unrelated or unsolicited
assets are not automatically traded or disposed of. Do not mark an
external flow as internal to bypass a safeguard.

The dashboard distinguishes no proposed action, a blocked or expired
evaluation, and an indicative allocation change. It also exposes the adjusted
peak, selected return and drawdown, confirmed microcredits and temporary
provisional amount. A corrected reconciliation invalidates prior indicative
proposals. No executable quotes, execution, or signing have been added.


### RPC response limits and journal recovery (0.31.1)

RPC responses use method-specific bounded reads: 64 KiB for scalar calls,
2 MiB for block and transaction objects, and 8 MiB for receipts and log
queries. Oversized responses are rejected explicitly rather than parsed as
truncated JSON. Errors distinguish malformed JSON, invalid envelopes,
unavailable objects and invalid object shapes without exposing provider
response bodies or credentials.

The journal retains the last committed range and retries transient failures
on a later invocation after a 120-second backoff. An oversized log query
also reduces the next scan range; an oversized receipt cannot be split and
halts the batch with an explicit diagnostic. A failed batch never skips a
transaction or advances the cursor. The displayed finalized head on a failed
poll is the last successfully observed head, not a current measurement.
Provider fallback rules are unchanged; a custom HTTPS RPC can be configured
explicitly via REBALANCIUM_RPC_URL if necessary.

Existing sessions, journal databases and cron commands need no migration or
reinitialization. Upgrade the code and let the next scheduled scan resume.


### Declared external USDC reserve — rUSDC (0.32.0)

This existing bookkeeping token must remain distinct from the planned
asset-backed rUSDC treasury shares described in [VISION.md](VISION.md).
The contracts will have different addresses; the symbol alone is ambiguous.

rUSDC is a personal **non-transferable bookkeeping token**, not a stablecoin,
financial claim, collateral position, market asset or proof of external funds.
Its owner declares their external USDC-equivalent reserve; no one redeems it for
money and no real assets belong in the contract. The advisor counts it in the
USDC allocation at the current native USDC USD mark; it is never spendable.
Only an explicit Base contract selected by the operator is read. No private
reserve contract address is sent to the pricing service. No deployment,
transaction construction, signing or submission is performed by Rebalancium.

1. Review `contracts/RUSDC.sol`. Compile in Remix with Solidity **0.8.24**,
   optimizer disabled, EVM version Paris. Test on a test network first if
   desired. Deploy to Base using your wallet, with the monitored wallet as
   `owner_`. Verify source and owner; the contract starts with zero supply.
   Never send USDC or ETH to the contract. No transfer or approval is supported,
   and the owner is immutable. A lost owner key cannot be recovered.
2. Before minting anything, register your verified contract in the local session:

   ```sh
   python3 scripts/selfcustody.py --session reports/selfcustody-ledger set-reserve YOUR_CONTRACT_ADDRESS
   python3 scripts/selfcustody.py --session reports/selfcustody-ledger update
   python3 scripts/wallet_valuation.py --session reports/selfcustody-ledger update
   ```

   Registration is optional and one-time per session. It checks Base, six
   decimals, owner identity and a zero balance via a read-only RPC observation.
   It does not authenticate arbitrary bytecode; the operator must verify the
   exact deployed source. Existing observations and journal history remain.
   A new valuation block may be needed after registration.
3. Use your wallet to call `mint(amount)` on the contract. One rUSDC is one
   million raw units: `200000000` declares 200 USDC. Use `burn(amount)` to
   remove units; only the owner may mint or burn. Both produce Transfer logs.
   Confirm only actual external reserves, net of withdrawals, and manually
   update the declared balance as accrued yield or actual losses change it.
   Do not include an on-chain USDC balance already observed by Rebalancium.
4. Review the existing movement journal and reconcile actual external flows.
   A new reserve declaration of capital not previously counted is an external
   contribution; a mint for earned interest is not a contribution. Do not
   classify deposits as income. When repatriating, **burn first**, then move
   the matching USDC into the wallet. Do not act on intermediate proposals;
   wait for observations of both legs and reconcile. If both legs appear in
   the same observation, the combined selected capital flow is zero (account
   for any unrelated flows separately). If they appear in separate samples,
   classify the temporarily unobserved funds out of the selected sleeve at
   the burn, then back into the sleeve at receipt, using the observed USD
   values. This avoids recording an artificial gain/drawdown from the transit.
   Reconcile both together after verifying the transfers. Gas remains a
   separate observed native ETH movement; when mixed assets change, use the
   explicit selected-flow fields. Existing bounded USDC microcredit rules
   remain; do not use micro-sized transfers for reserve funding.
5. The shadow advisor shows real wallet USDC, declared external reserve and an
   estimated real USDC funding shortfall, using the existing swap friction
   assumptions. An order needing funds is expressly conditional; the reserve
   might not be withdrawable. Repatriation and burn gas are not included in
   the swap estimate. Refresh and reconcile before acting on a new proposal.
   The reserve is not priced by the market, verified as backed or automatically
   synchronized with Morpho or any other provider. Never trade rUSDC.

The local dashboard serves `web/rusdc.svg`, derived from the project logo with
an Aave Web3 Icons USDC badge (MIT notice in `licenses/aave-web3-icons-MIT.txt`).
The icon can be published as token metadata where supported; ERC-20 does not
standardize on-chain icons.

Optional isolated Solidity tests (not required by the Python/C++ toolchain).
Install [Foundry](https://getfoundry.sh/) (tested with Forge 1.7.1), then:

```sh
git submodule update --init contracts/lib/openzeppelin-contracts
make test-contracts
```

The test suite uses Forge's local EVM, a pinned OpenZeppelin Git submodule,
and native Solidity 0.8.24. No npm dependencies, external RPC or real
transactions are needed. See [contract testing](contracts/README.md).
Tests do not replace a third-party security audit.
