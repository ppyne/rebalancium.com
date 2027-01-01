# Aave V3 yield adapter (0.39.0)

**Local/fork research only; not audited, no real assets or public deployment.**
Target: reviewed modern Aave V3 Origin USDC reserve with virtual underlying
balance and backward-compatible reserve ABI. This is a supply-only adapter,
not an Aave borrowing strategy. No leverage, debt delegation, rewards,
arbitrary recipient, rescue or price oracle.

## Contract and identity

`AaveV3YieldAdapter(asset, manager, pool, aToken)` binds the six-decimal
asset, Treasury Manager, pool and aToken addresses; checks underlying,
pool identity, the reserve's aToken and variable debt token, decimals,
indexes, reserve ID, and the modern virtual-liquidity interface. Nonzero
stable debt is unsupported. Checks are structural, not authentication:
Aave pool and aToken are upgradeable proxies. Before registration review
the intended deployment, implementation, addresses provider, current
reserve configuration and upgrade/governance risk. Re-review upgrades.

| Method | Meaning |
| --- | --- |
| `pool()`, `aToken()`, `variableDebtToken()` | Immutable reviewed identities |
| `asset()`, `vault()` | Immutable underlying and manager |
| `positionScaledBalance()` | Actual aToken scaled units |
| `totalAssets()` | Adapter idle USDC + actual aToken balanceOf(adapter) |
| `maxDeposit()` | Conservative supply capacity, status and index-aware cap |
| `maxWithdraw()` | Adapter cash plus min(aToken balance, actual reserve cash, virtual cash) |
| `deposit(assets)` | Manager-only, exact underlying supply and nonzero scaled shares; temporary approval |
| `withdraw(assets)` | Manager-only, local idle first; exact amount from pool or revert |

aToken `balanceOf` reflects the liquidity index, whereas scaled units remain
constant as interest accrues. Do not separately add indexed interest to
balanceOf or count the underlying held by the Aave reserve in NAV.
The reserve cash is only used as a liquidity bound. Aave nominal claims are
not guaranteed realizable during insolvency or illiquidity; no external
market-price haircut or recovery oracle is implemented.

## Supply cap and liquidity

Reserve configuration bits follow Aave's current legacy ABI: decimals
48–55, active 56, frozen 57, paused 60, supply cap 116–151. Inactive,
frozen or paused reserves accept no deposits. Inactive or paused reserves
permit only local adapter cash to be returned; frozen reserves may be
unwound if otherwise liquid.

Supply cap is expressed in whole tokens; convert to raw USDC with 1e6.
Zero cap means no configured supply cap. Bound by the virtual-balance and
scaled-balance uint128 storage limits. For a nonzero cap, conservative
current occupancy is:

```
indexedSupply = ceil((scaledTotalSupply + accruedToTreasury) * normalizedIncome / 1e27)
pendingDebtInterest = ceil(scaledVariableDebt * (normalizedVariableDebt - storedVariableBorrowIndex) / 1e27)
room = max(capRaw - indexedSupply - pendingDebtInterest - 2, 0)
```

The pending interest bound assumes all accrued variable debt interest
could accrue to the treasury, so it deliberately overestimates treasury
accrual rather than risk overquoting capacity. Nonzero stable debt or
inconsistent indexes/identity fail closed. This is a snapshot, not an
execution guarantee or an authorization to exceed Aave caps.

Aave withdrawal liquidity is bounded by the actual underlying balance at
the aToken contract, the pool's virtual underlying balance and our
aToken nominal claim. Donations or differences between physical and
virtual cash do not manufacture withdrawable liquidity.

## Rounding, collateral and emergency operation

The adapter checks actual underlying movement, reported withdrawal amount,
temporary approvals (reset to zero) and actual scaled/nominal token deltas.
Aave's mint/burn math can cause a small raw-unit difference. Both adapter
and the existing explicit treasury adjustment bound absolute drift to at
most two raw USDC units per operation. The ordinary strict rebalance and
holder exit policy is unchanged. Larger rounding effects, fees or unexpected
deltas revert. No cumulative loss budget or universal slippage policy.

Aave may automatically use the first supplied position as collateral.
The adapter explicitly disables that reserve's collateral usage after
supply and verifies the user configuration; borrowing bits are checked
for every NAV/limit quote and execution. There is no borrowing interface.
A third-party aToken donation may enable collateral in Aave outside our
own supply call, but does not confer any borrowing capability. Other
tokens donated to the adapter are not valued.

If quote/identity fails, NAV reverts and the managed vault fails closed.
Pause new investments when necessary; pre-position idle cash through
operator adjustment and exact idle recall for holder exits. Funding or
withdrawing is not possible if the real protocol is paused/illiquid or
the token/freeze prevents transfers. Do not treat quoted liquidity as a
guarantee of exit under every rounding or protocol state.

## Reference Base fixture and source

| Contract | Base address |
| --- | --- |
| USDC | `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913` |
| Aave V3 Pool | `0xA238Dd80C259a72e81d7e4664a9801593F98d1c5` |
| aBasUSDC | `0x4e65fE4DbA92790696d040ac24Aa414708F5c0AB` |
| Variable debt token | `0x59dca05b6c26dbd64b5381374aAaC5CD05644C28` |

- [Aave V3 Base address book](https://github.com/aave-dao/aave-address-book/blob/main/src/AaveV3Base.sol)
- [Aave reserve model](https://aave.com/docs/aave-v3/concepts/reserve)
- [Reserve status semantics](https://aave.com/docs/mcp/safety)
- [Aave V3 Origin implementation](https://github.com/aave-dao/aave-v3-origin)
- [ValidationLogic](https://github.com/aave-dao/aave-v3-origin/blob/main/src/contracts/protocol/libraries/logic/ValidationLogic.sol)
- [ReserveLogic](https://github.com/aave-dao/aave-v3-origin/blob/main/src/contracts/protocol/libraries/logic/ReserveLogic.sol)

The fork profile is pinned to Base block 77975036. The fork test exercises
real contracts with synthetic local balances, performs supply/withdrawals,
verifies no collateral/debt, advances local time seven days with unchanged
scaled shares and rUSDC supply, and then performs another exit. A separate
test registers Aave and Morpho V2 in a single manager and verifies the sum of
actual position valuations and cash. No funds are transferred on Base and
no investment recommendation is implied. See [operations](../OPERATIONS.md#base-aave-v3-fork-research-0390).

Reference run: 84 offline tests passed with 4,096 runs per fuzz test
(57,344 fuzz cases). All seven fork tests passed at Base block 77975036,
including the two new Aave scenarios:

| Scenario | NAV before seven-day local warp (raw USDC) | NAV after |
| --- | ---: | ---: |
| Aave after 10 USDC holder exit | 89999999 | 90027660 |
| Combined Aave + Morpho V2 (40 USDC each, remainder idle) | 99999998 | 100060208 |

Scaled aToken units, external Morpho shares and rUSDC supply stayed constant
through the warp. The combined test recalls five USDC from each position
and pays a ten-USDC holder exit. These fork-only measurements use frozen
intervening market state and are not forecasts or actual earnings.
