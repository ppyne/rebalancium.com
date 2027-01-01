# Morpho V1 / V1.1 adapter (0.37.0)

**Experimental, local/fork testing only. No live deployment or actual funds.**
This is an ERC-4626 adapter for a reviewed MetaMorpho V1/V1.1 vault with
meaningful owner-specific max functions. It is not a Morpho Vault V2 adapter.

## Contract and accounting

`MorphoV1YieldAdapter(asset, manager, morpho)` binds immutable underlying,
controller and external ERC-4626 vault. Structural checks require the same
asset; they do not prove protocol identity or code authenticity.
Only the bound controller can deposit or withdraw. The adapter holds the
external receipt shares itself; no arbitrary recipient, reward claim,
force-deallocation, or privileged asset rescue.

| Method | Meaning |
| --- | --- |
| `morpho()` | Immutable external ERC-4626 address |
| `asset()`, `vault()` | Immutable underlying and manager |
| `positionShares()` | Actual external receipt share balance |
| `totalAssets()` | Adapter idle underlying plus external convertToAssets(actual shares) |
| `maxDeposit()` | External maxDeposit(adapter) |
| `maxWithdraw()` | Local cash plus min(external maxWithdraw(adapter), previewRedeem(shares)), capped by NAV |
| `deposit(assets)` | Manager-only exact input, temporary approval, deposit, share delta and preview checks |
| `withdraw(assets)` | Manager-only local cash first, then exact external withdraw, verify cash/share deltas |

External share decimals need not match rUSDC decimals. All asset quantities
use raw USDC units (1e6 per USDC). ERC-4626 share conversions reflect net
position valuation, not a price oracle and not a promise of liquidity.
Quote failures propagate. Share or cash donations can change NAV. Unclaimed
reward tokens are not valued or harvested. External share dust can persist.

## Explicit integer rounding policy

An external ERC-4626 deposit or withdrawal can change aggregate NAV by one
or more raw units because the external share conversion rounds. The existing
strict manager `rebalance()` and normal holder withdrawal/recall paths
continue to require exact NAV and position deltas; even a one-unit
discrepancy reverts.

For this research version the operator may explicitly call
`ManagedRUSDCVault.adjustTreasuryPosition(index, assets, invest, maxDrift)`.
It forwards to manager `adjustPosition` (vault-only). There is a fixed ceiling
of 2 raw underlying units per operation (0.000002 USDC); the caller can
choose 0, 1 or 2. Both positive and negative discrepancies are bounded and
the true resulting NAV is reported, not corrected artificially.

- Investment is permitted only while unpaused, into a registered position,
  within its target, cap, quoted capacity and manager cash above the idle target.
- Liquidation is also available paused, limited to reported NAV and liquidity.
  It leaves proceeds as manager idle. Use `recoverTreasuryIdle` to move that
  cash to the vault, then holder exits can use that cash without external
  rounding. No funds are transferred to the operator.
- Exact underlying transfers, temporary approvals, unchanged other position
  values and aggregate NAV/position drift are verified atomically. The
  `PositionAdjusted(adapter,invest,assets,navBefore,navAfter)` event records
  the measured NAV. Repeated operations may accumulate rounding effects;
  no cumulative loss budget, keeper, or automatic retry is implemented.
- This is not a general slippage allowance. Larger rounding, fees,
  repricing or unexpected deltas cause rollback. The public maxWithdraw
  and maxRedeem may still overstate executable strict exits by advertising
  technically liquid external assets that would incur rounding; pre-position
  cash and re-read limits. User-specified on-chain slippage and a complete
  liquidity-aware withdrawal policy remain release gates.

## Vault families are not interchangeable

The official Morpho documentation states that V2's four ERC-4626 max
functions always return zero. V2 requires separate on-chain capacity,
gates and liquidity-adapter logic; use the [dedicated V2 adapter](MORPHO-V2.md)
introduced in 0.38.0 rather than the V1 adapter. Links:
- [Morpho deposit and withdrawal documentation](https://docs.morpho.org/developers/earn/tutorials/assets-flow/)
- [Morpho vault mechanics](https://docs.morpho.org/developers/earn/concepts/vault-mechanics/)
- [Steakhouse Prime USDC V1 on Base](https://app.morpho.org/base/vault/0xBEEFE94c8aD530842bfE7d8B397938fFc1cb83b2/steakhouse-prime-usdc)
- [Steakhouse Prime Instant V2 addresses](https://www.steakhouse.financial/docs/products/vault-products/current/prime-instant)
- [Steakhouse High Yield Instant V2 addresses](https://www.steakhouse.financial/docs/products/vault-products/current/high-yield-instant)

## Local and fork verification

See [operations](../OPERATIONS.md#base-fork-research-0370). Standard tests
use only an ERC-4626 test double with real integer rounding, caps, liquidity
and faults. The separate opt-in Foundry fork profile compiles and exercises
a real V1 address on a chosen Base block. Never use `--broadcast`, keys,
or a live RPC with transaction-writing commands. No recommendation to
deposit into any legacy or current vault is implied by the test selection.

Reference run: Foundry 1.7.1, Base block **77975036**, Cancun EVM in the
fork profile, both fork tests passed. The normal profile remains Paris.
The 65-test offline suite passed with 4,096 runs per fuzz test (45,056 cases).
The fork test advances local time seven days after a partial exit, without
additional share issuance. Actual external conversion increased aggregate NAV
from 89,999,999 to 90,030,897 raw USDC in the reference run. This is fork-only
accrual with frozen intervening market activity, not realized income or an
APY forecast.
