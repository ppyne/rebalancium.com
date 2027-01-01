# Spark Savings V1 sUSDC adapter (0.40.0)

**Local/fork research only.** No public deployment, real funds, production
readiness or guaranteed return. This is the synchronous Spark USDC Savings
Vault V1 on Base, not SparkLend, sUSDS held directly, or asynchronous Spark
Prime/V2 vaults. Do not select by token symbol alone.

## Reviewed Base fixture

Chain ID 8453, fork block 77975036. Verified by read-only RPC calls at that block.

| Component | Address |
| --- | --- |
| Native USDC (6 decimals) | `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913` |
| Spark USDC Vault sUSDC (18 decimals; UUPS proxy) | `0x3128a0F7f0ea68E7B7c9B00AFa7E41045828e858` |
| ERC-1967 implementation at fixture block | `0x6ACC02ddd82206a44ff4EC13977E63d1a29C7723` |
| PSM | `0x1601843c5E9bC251A3272907010AFa41Fa18347E` |
| Rate provider | `0x65d946e533748A998B1f0E430803e39A6388f7a1` |

Sources: [Spark canonical Base registry](https://github.com/sparkdotfi/spark-address-registry/blob/master/src/Base.sol),
[reviewed UsdcVaultL2 source at 78d37c8](https://github.com/sparkdotfi/spark-vaults/blob/78d37c8/src/UsdcVaultL2.sol).
The fork quote for one sUSDC was 1.121771 USDC (raw 1121771).
The address and code checks do not authenticate future upgrades.

## Contract and accounting

Deploy `adapters/SparkYieldAdapter.sol:SparkYieldAdapter` with
`(USDC, manager, sUSDC)` after the managed vault and manager have been
deployed and bound. Immutable `asset()`, `vault()` (the manager), and
`spark()` identify the position. The constructor checks distinct contract
addresses and matching underlying. Operators must verify the exact deployed
interface, implementation, PSM, rate provider, backing and permissions.

The adapter holds actual sUSDC shares; Spark internally routes USDC through
its PSM into sUSDS. No direct underlying swap, extra asset position or
borrowing by Rebalancium. `positionShares()` returns the actual share
balance. Adapter NAV is:

```
USDC.balanceOf(adapter) + sUSDC.convertToAssets(sUSDC.balanceOf(adapter))
```

All amounts returned to the manager are raw USDC, regardless of share
decimals. The manager adds this NAV only once. The conversion is an
administered protocol rate, not a market price or a guarantee of
realizable backing; rate freshness and solvency require separate monitoring.

- Entry capacity: Spark `maxDeposit(adapter)` (PSM sUSDS inventory).
- Exit liquidity: idle adapter USDC plus the smaller of Spark
  `maxWithdraw(adapter)` (PSM USDC pocket and holder claim) and
  `previewRedeem(positionShares())`, capped at NAV by the base adapter.
  Spark's rounding can conservatively leave dust; no force redemption.
- Only the manager can call adapter deposit/withdraw. Approve exactly
  the supply amount and reset allowance afterwards. Use Spark's bounded
  deposit/withdraw overloads with the immediate preview as minShares/
  maxShares; referral is zero. Reject zero shares, unexpected return
  values, incorrect cash/share movement and failed protocol quotes.
- Existing manager strict normal-operation NAV policy is unchanged.
  Use explicit `adjustTreasuryPosition(index, assets, invest, maxDrift)`
  only for reviewed rounding up to two raw USDC units per operation;
  no general slippage allowance. If larger drift or failure occurs, stop.
- Events: `SparkDeposited(assets, shares)`, `SparkWithdrawn(assets, shares)`
  plus base adapter and manager events.

## Verification and operating procedure

See [operations](../OPERATIONS.md#base-spark-fork-research-0400).
Use synthetic fork USDC only. Register an empty adapter through the vault
operator, configure targets and caps, fund the treasury and pre-check
capacity, target headroom and liquidity. On exit, recall with an explicit
bounded adjustment if necessary, recover idle USDC, then execute a normal
holder withdrawal. Do not assume the nominal target is always executable
after a rounding change in NAV.

Seven local tests include one fuzz test covering share precision, NAV,
gain/loss, liquidity, capacity, permission, failure and exact cash movement.
The double is an ERC-4626 mock, not a faithful simulation of PSM internals.
Two Base fork tests validate Spark alone and Spark/Aave/Morpho V2 combined.
Seven-day local time warps changed NAV from 89.999999 to 90.028619 USDC
and 99.999997 to 100.064399 USDC respectively; holder supply stayed fixed
and subsequent exact withdrawals succeeded. These are historical fork
simulations, not predicted returns or earned money.

Monitor rate-provider updates, sUSDC proxy/implementation and PSM changes,
USDC pocket inventory, backing/solvency, depeg and governance risk, allowance,
adapter value and actual cash. On unexpected changes pause new investment,
review and recall only available liquidity. Spark, Aave and Morpho can have
correlated exposures: protocol diversification does not eliminate risk.
No sUSDS direct holding, cross-chain bridge, Spark V2/Prime, revenue sharing,
keeper, production emergency governance or independent audit in this release.
