# Rebalancium

An open-source quantitative portfolio engine for algorithmic rebalancing,
historical backtesting, and future decentralized execution.

**Version:** 0.1.0 | **License:** BSD-3-Clause |
**Website:** [rebalancium.com](https://rebalancium.com)

Rebalancium is currently an offline research prototype. It does not connect
to wallets, place orders, or execute blockchain transactions.

## Build and test

Requires a C++17 compiler and Make. Python 3 is required only for the test suite.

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

1. Minute/hour histories, multi-period and out-of-sample evaluation.
2. Trade journals, equity curves, and rolling volatility.
3. Adaptive rebalancing thresholds based on fees and volatility.
4. DEX execution and variable lending yield models.
5. Formal testing before any smart contract or wallet integration.

## Development principles

English code, comments, documentation, interfaces and commit messages.
Minimal dependencies, reproducible research, energy efficiency,
self-custody, transparency, and decentralized execution.

See LICENSE for the BSD 3-Clause terms.
