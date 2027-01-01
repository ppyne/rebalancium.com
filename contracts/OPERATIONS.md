# Contract deployment and operations (0.47.0)

**Local research only.** This runbook deploys mock contracts on a disposable
Anvil chain. No real USDC, live RPC, wallet keys, real protocol adapters or
public deployment. Do not send funds to any test address. The local unlocked
account is public and must never be funded on a real network.

## Contract inventory and deployment order

| Contract | Constructor | Role and authority |
| --- | --- | --- |
| `MockUSDC` | `(6)` | Test underlying; unrestricted mint/burn, no economic value |
| `RUSDC` | `(owner)` | Optional legacy personal bookkeeping; owner-only mint/burn; no underlying, no redemption |
| `RUSDCVault` | `(asset)` | Optional standalone ERC-4626 reference; idle assets only; no admin mint |
| `ManagedRUSDCVault` | `(asset, operator)` | ERC-4626 shares and integrated NAV; immutable governance, configurable executor/guardian |
| `TreasuryManager` | `(asset, managedVault)` | Fixed allocation registry, idle liquidity and NAV; only vault may mutate |
| `IYieldAdapter` | none | Interface, not deployable |
| `BaseYieldAdapter` | `(asset, manager)` | Abstract exact-transfer adapter, not deployable |
| `FluidYieldAdapter` | `(asset, manager, fUSDC, liquidity)` | Fork-only Fluid Lending fUSDC; shared Liquidity |
| `CompoundV3YieldAdapter` | `(asset, manager, comet)` | Fork-only Comet base-USDC supply adapter; no borrowing |
| `SparkYieldAdapter` | `(asset, manager, sUSDC)` | Fork-only Spark V1 synchronous USDC savings adapter |
| `AaveV3YieldAdapter` | `(asset, manager, pool, aToken)` | Fork-only Aave V3 Origin supply adapter, no borrowing |
| `MorphoV2YieldAdapter` | `(asset, manager, vaultV2, reviewedAdapter)` | Fork-only V2 with reviewed Blue liquidity route |
| `MorphoV1YieldAdapter` | `(asset, manager, externalVault)` | Fork-only concrete ERC-4626 V1/V1.1 adapter; not part of local mock demo |
| `MockYieldAdapter` | `(asset, manager)` | Test position; deploy three instances; deployer is simulator |
| `TreasuryObservatory` | `(managedVault)` | Stateless read-only snapshot, deploy after binding; no authority | 
| `src/Contracts.sol` | none | Import-only compilation entry point, not deployable |

Deploy the managed vault before its manager, then deploy adapters bound to that
manager. Legacy and baseline vaults are independent and optional. All three
tokens have symbol rUSDC; identify them by chain ID and address, not ticker.
The legacy token has six decimals and the two vault share tokens have 18.
No conversion or migration of legacy balances is implemented.

## Prerequisites and executable local demo

From the repository root, with Foundry, Python 3 and Bash:

```sh
git submodule update --init contracts/lib/openzeppelin-contracts
make test-contracts
forge test --root contracts --offline --fuzz-runs 4096
```

In terminal 1, start a fresh disposable local chain (keep it running):

```sh
anvil --host 127.0.0.1 --port 18545
```

In terminal 2, from the repository root:

```sh
bash contracts/script/local-treasury-demo.sh
```

The script verifies the local RPC, chain ID 31337 and Anvil-specific RPC.
It uses only the first public unlocked Anvil account, and prints contract
addresses and verifies transactions and balances. No environment secret is
needed. The script deploys the local mock contract inventory and the Observatory,
binds the manager, sets three mock allocations, deposits and rebalances
1,000 mock USDC, simulates +80 / -30 USDC, locks 480 USDC and withdraws
150 USDC. Expected final NAV: 900 mock USDC. It leaves the chain running so
you can inspect it. Restart Anvil for a clean run; addresses may change.
The script is not a production deployer.

## Manual procedure (same disposable chain only)

Use the addresses printed by the script or start fresh and deploy with
`forge create --root contracts --offline --rpc-url "$RPC" --from "$ACCOUNT"
--unlocked --broadcast <source-path>:<contract> --constructor-args ...`.
Replace placeholders with arguments in the inventory above. Use the exact
artifact/source path, for example `ManagedRUSDCVault.sol:ManagedRUSDCVault`.
Record the chain ID, commit, compiler and deployment transaction hashes.
The script uses JSON deployment output to obtain addresses.

```sh
export RPC=http://127.0.0.1:18545
export ACCOUNT=0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266
# Set TOKEN, VAULT, MANAGER, A, B and C to printed addresses.
call() { cast call --rpc-url "$RPC" "$@"; }
send() { cast send --rpc-url "$RPC" --from "$ACCOUNT" --unlocked "$@"; }
```

Verify the contract code is nonempty, and compare the expected source,
compiler, immutable arguments and addresses. For example:

```sh
cast code --rpc-url "$RPC" "$VAULT"
call "$VAULT" 'asset()(address)'
call "$VAULT" 'operator()(address)'
call "$MANAGER" 'asset()(address)'
call "$MANAGER" 'vault()(address)'
call "$A" 'asset()(address)'
call "$A" 'vault()(address)'
call "$MANAGER" 'allocationCount()(uint256)'
call "$MANAGER" 'idleWeightBps()(uint16)'
call "$MANAGER" 'totalAssets()(uint256)'
```

Repeat adapter checks for B and C. Before binding, the manager must have no
positions, zero NAV and a 100% idle target; vault supply must be zero. After
deployment, the operator binds the manager **once**, irreversibly:

```sh
send "$VAULT" 'bindTreasury(address)' "$MANAGER"
call "$VAULT" 'treasury()(address)'
```

Do not repeat binding on the already configured demo. An ABI identity check
is not bytecode authentication; verify exact trusted deployments, not simply
reported identity or symbol.

### Configure and allocate (operator)

Use raw units: USDC 1e6, shares 1e18, weights in bps (10,000 = 100%).
The following example assumes a newly bound vault. Caps here are 1,000
mock USDC per position, not recommendations for a real allocation.

```sh
send "$VAULT" 'configureTreasury((address,uint16,uint256)[],uint16)' \
  "[($A,4000,1000000000),($B,3000,1000000000),($C,2000,1000000000)]" 1000
send "$TOKEN" 'mint(address,uint256)' "$ACCOUNT" 1000000000
send "$TOKEN" 'approve(address,uint256)' "$VAULT" 1000000000
call "$VAULT" 'previewDeposit(uint256)(uint256)' 1000000000
send "$VAULT" 'deposit(uint256,address)' 1000000000 "$ACCOUNT"
send "$VAULT" 'fundTreasury(uint256)' 1000000000
send "$VAULT" 'rebalanceTreasury()'
```

A deposit stays in vault cash until explicitly funded. Manager targets apply
to manager NAV, not to the total vault NAV, so vault cash adds to the overall
reserve. Caps, insufficient liquidity and rounding may prevent exact targets.
The manager's registry is limited to eight distinct adapters and weights
including idle must sum to 10,000. Set an adapter weight to zero and
rebalance to exit it before removing its zero-NAV entry. Keep its entry if
any assets remain locked. Never remove an adapter by assuming a failed quote
is zero. Configuration does not itself rebalance.

### Monitor, deposit, withdraw (holder)

```sh
call "$VAULT" 'totalAssets()(uint256)'
call "$VAULT" 'totalSupply()(uint256)'
call "$VAULT" 'convertToAssets(uint256)(uint256)' 1000000000000000000
call "$VAULT" 'balanceOf(address)(uint256)' "$ACCOUNT"
call "$VAULT" 'availableLiquidity()(uint256)'
call "$VAULT" 'maxWithdraw(address)(uint256)' "$ACCOUNT"
call "$VAULT" 'maxRedeem(address)(uint256)' "$ACCOUNT"
call "$MANAGER" 'liquiditySnapshot()(uint256,uint256)'
call "$MANAGER" 'snapshot()((uint256,uint256,uint256,uint256[],uint256[]))'
call "$MANAGER" 'allocation(uint256)((address,uint16,uint256))' 0
call "$A" 'totalAssets()(uint256)'
call "$A" 'maxWithdraw()(uint256)'
call "$VAULT" 'previewWithdraw(uint256)(uint256)' 1000000
send "$VAULT" 'withdraw(uint256,address,address)' 1000000 "$ACCOUNT" "$ACCOUNT"
```

The ERC-4626 holder may instead `mint(shares,receiver)` after approving the
previewed underlying, or `redeem(shares,receiver,owner)`. For delegated exits,
the owner must approve the spender on the **share token**. Share transfers
are independent of underlying transfers. Use the appropriate preview and
max methods before each operation; previews are not guaranteed between
blocks. No on-chain user-defined slippage limit exists yet. The local
commands are not safe execution recipes for live market conditions.

### Operator and incident procedure

- Observe NAV, supply, idle cash, position values, liquidity and configuration
  nonce in the same block; alert on failed reads and unexpected deltas.
- Monitor ERC-4626 Deposit/Withdraw and ERC-20 Transfer events,
  TreasuryBound/PauseChanged/TreasuryFunded/TreasuryRecalled/
  TreasuryIdleRecovered/TreasuryRebalanced, and manager configuration,
  Funded, IdleReturned, LiquidityReturned and Rebalanced events.
- If necessary pause issuance, funding and rebalancing:
  `send "$VAULT" 'setPaused(bool)' true`. Holder withdrawals remain available
  only when their NAV and liquidity are known; configuration and recall remain
  operator-authorized while paused.
- Move exact available liquidity to vault idle:
  `send "$VAULT" 'recallTreasuryLiquidity(uint256)' 1000000`.
  Cash is used first; remaining shortfall is withdrawn from selected
  shared-liquidity group representatives in registry order.
  Never send funds to the operator as an emergency procedure.
- If quotes fail, NAV/previews revert and max functions conservatively return
  zero. Known manager idle may still be recovered to the vault with
  `send "$VAULT" 'recoverTreasuryIdle(uint256)' 1000000`. This is not a
  shareholder exit and cannot resolve loss of the remaining valuation.
- Diagnose faulty quotes, illiquidity, token freezes, failed transactions
  and balance discrepancies before re-enabling new issuance. Do not lower
  reported NAV artificially. Recovery cannot bypass an insolvent protocol,
  permanent quote failure or unavailable liquidity.
- Resume only after verification: `send "$VAULT" 'setPaused(bool)' false`.
  The operator can change targets but cannot mint shares or withdraw to an
  arbitrary address. The operator is immutable; key rotation and multisig
  policies are not implemented. Loss of operator access prevents investment
  operations; holder exits still depend on functioning quotes and liquidity.

## Release and live-deployment gates

The local mock demo is a test-only accounting and execution model; simulated
gains are token minting, not interest. The V1 adapter and Base fork procedure
below are research-only; no live deployment, oracle, strategy keeper,
dashboard integration or migration.
Before any live deployment: verify network and asset identity, implement
and review real adapter valuation and liquidity semantics, slippage/rounding
and asynchronous exits, operator rotation/multisig/governance, independent
audit, fork and invariant testing, deployment verification, monitoring,
emergency policy and applicable regulatory requirements. Never deploy mocks
with actual assets or treat this runbook as live deployment authorization.

## Base fork research (0.37.0)

Reference validation: both fork tests passed at Base block `77975036`
with Forge 1.7.1 and the Cancun EVM profile. Default offline tests remain
on Paris. The public RPC may require a different recent block for repeat runs.

No actual assets or public transactions. Run Forge locally; only read-only
RPC queries leave the machine. The separate profile does not run as part of
the default offline test suite.

```sh
make test-contracts
forge test --root contracts --offline --fuzz-runs 4096
export BASE_RPC=https://mainnet.base.org
export BASE_BLOCK=77975036
# If unavailable on your provider, use a recent block instead:
# export BASE_BLOCK=$(cast block-number --rpc-url "$BASE_RPC")
echo "$BASE_BLOCK"
FOUNDRY_PROFILE=fork forge test --root contracts --offline \
  --fork-url "$BASE_RPC" --fork-block-number "$BASE_BLOCK" -vv
```

Record the exact block number and use it to reproduce a result. An archive
RPC may be required for older state; public RPCs can throttle or reject
fork queries. If needed replace BASE_RPC locally with your own read-only
provider URL; never put API keys into Git or logs. Do not use any wallet key,
`--broadcast` or `cast send` pointing at BASE_RPC.

At the reference block a seven-day local time advance after the 10-USDC exit
changed the aggregate NAV from 89.999999 to 90.030897 mock/fork USDC while
external and rUSDC share counts stayed unchanged. No public chain state changed;
this is not a forecast or actual earnings.

The profile tests address/asset identity, a 100-USDC synthetic balance on
the local fork, managed investment and withdrawal against Steakhouse Prime
USDC V1, and the zero-max behavior of Prime Instant V2. The test discovers
and sets only its own USDC balance slot on the fork; this is a test-only
state override, not genuine USDC issuance and does not change public state.
The pinned addresses are reference fixtures, not investment recommendations.
The V1 fork must have adequate deposit capacity and liquidity at the chosen
block; a failure is meaningful and must not be hidden.

| Fixture | Base address |
| --- | --- |
| Native USDC | `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913` |
| Steakhouse Prime USDC V1 | `0xBEEFE94c8aD530842bfE7d8B397938fFc1cb83b2` |
| Steakhouse Prime Instant V2 (negative compatibility check) | `0xbeef0e0834849aCC03f0089F01f4F1Eeb06873C9` |

For future local Anvil fork experiments, start Anvil with a pinned
`--fork-url "$BASE_RPC" --fork-block-number "$BASE_BLOCK" --host 127.0.0.1
--port 18545`. All deployment and transaction RPC traffic must target the
loopback endpoint exclusively. The existing mock demo expects chain ID
31337 and does not deploy the Morpho adapter. The fork test above is the
preferred reproducible validation without an unlocked account or real key.

### Manual configuration on a disposable fork

After deploying the managed vault and manager, deploy
`adapters/MorphoV1YieldAdapter.sol:MorphoV1YieldAdapter` with
constructor arguments `(asset, manager, externalVault)` (all addresses).
Confirm `asset()`, `vault()`, `morpho()`, `positionShares()`,
`totalAssets()`, `maxDeposit()` and `maxWithdraw()`; authenticate the
external contract and verify the intended Base block, asset, implementation,
limits and underlying risks before registering. Configure the empty adapter
in the manager allowlist using the vault as described above; note its index.
Use only synthetic fork funds. From the local unlocked operator, with the
local `send` / `call` wrappers above (not a public endpoint):

```sh
# Example index 0, 50 USDC, invest, tolerance 2 raw units
send "$VAULT" 'adjustTreasuryPosition(uint256,uint256,bool,uint256)' 0 50000000 true 2
call "$VAULT" 'totalAssets()(uint256)'
call "$MANAGER" 'allocation(uint256)((address,uint16,uint256))' 0
# Liquidate 10 USDC to manager idle and move it to vault cash.
send "$VAULT" 'adjustTreasuryPosition(uint256,uint256,bool,uint256)' 0 10000000 false 2
send "$VAULT" 'recoverTreasuryIdle(uint256)' 10000000
```

Use the precise amounts that fit current position, cap, idle target and
liquidity. Operator-only adjustments emit the manager's PositionAdjusted
event and reflect actual NAV. A tolerance of 2 is a maximum per call, not
a fee or guaranteed execution. Standard rebalances and holder exits retain
exact-NAV checks and can revert when using a rounding external position.
Pre-position idle cash for exits. For full specification and V2 limits see
[the Morpho adapter guide](adapters/MORPHO.md).

## Base V2 fork research (0.38.0)

The separate fork profile now exercises Prime Instant V2 and High Yield
Instant V2 independently and together in one managed vault. No real funds,
wallet keys or broadcast. For the reproducible reference block:

```sh
make test-contracts
forge test --root contracts --offline --fuzz-runs 4096
export BASE_RPC=https://mainnet.base.org
export BASE_BLOCK=77975036
FOUNDRY_PROFILE=fork forge test --root contracts --offline \
  --fork-url "$BASE_RPC" --fork-block-number "$BASE_BLOCK" -vv
# V2 only:
FOUNDRY_PROFILE=fork forge test --root contracts --offline \
  --fork-url "$BASE_RPC" --fork-block-number "$BASE_BLOCK" \
  --match-contract 'MorphoV2.*ForkTest' -vv
```

All five fork tests passed at that block with Foundry 1.7.1. Use an archive
RPC if the public provider cannot serve it. A more recent block can change
curator configuration and test results. Never broadcast to BASE_RPC. The
test credits synthetic USDC only on the fork; a separate test transaction
advances time seven days after initial deposit. This is not a forecast.

### V2 manual deployment/configuration on an isolated local fork

Use the loopback RPC wrappers from the earlier manual procedure. Deploy the
managed vault and manager, then
`adapters/MorphoV2YieldAdapter.sol:MorphoV2YieldAdapter` with constructor
arguments `(asset, manager, externalVaultV2, reviewedLiquidityAdapter)`.
The fourth argument is the **current external liquidity adapter**, not our
manager and not the external V2 vault. For the two reference pairs see
[the V2 adapter specification](adapters/MORPHO-V2.md). Inspect the exact
route and code at the reference block; decide explicitly whether it is
supported before setting allocations. Do not copy fixture addresses onto
a public deployment.

```sh
# V2 is the external vault; ROUTE is its reviewed current Blue adapter.
call "$V2" 'liquidityAdapter()(address)'
call "$V2" 'liquidityData()(bytes)'
call "$V2" 'asset()(address)'
# A is the newly deployed Rebalancium adapter.
call "$A" 'v2()(address)'
call "$A" 'reviewedLiquidityAdapter()(address)'
call "$A" 'blue()(address)'
call "$A" 'asset()(address)'
call "$A" 'vault()(address)'
call "$A" 'positionShares()(uint256)'
call "$A" 'maxDeposit()(uint256)'
call "$A" 'maxWithdraw()(uint256)'
call "$A" 'totalAssets()(uint256)'
```

Configure it as a new empty registry entry through `configureTreasury`
and fund manager cash as above. Use `adjustTreasuryPosition` for explicitly
bounded rounding (at most two raw USDC units) if ordinary strict rebalance
would revert. For a normal holder exit, first ensure cash is positioned in
the vault. The V2 route/cap/gate calculation does not allow arbitrary
adapters or force deallocation. Treat changed/unavailable routes, unexpected
gates, valuation failures and insufficient liquid backing as incident
conditions; pause new investment and recall available idle liquidity.

## Base Aave V3 fork research (0.39.0)

The Aave V3 adapter uses actual rebasing aUSDC balance, rather than external
ERC-4626 shares. It is supply-only; automatically enabled collateral is
disabled and user borrowing bits must be zero. Supply limits include accrued
treasury shares and a conservative upper bound on pending variable-debt
interest. Available withdrawals are bounded by actual and virtual underlying
cash and the account claim. A frozen reserve permits withdrawals; a paused
or inactive reserve does not permit protocol withdrawals.

```sh
make test-contracts
forge test --root contracts --offline --fuzz-runs 4096
export BASE_RPC=https://mainnet.base.org
export BASE_BLOCK=77975036
FOUNDRY_PROFILE=fork forge test --root contracts --offline \
  --fork-url "$BASE_RPC" --fork-block-number "$BASE_BLOCK" -vv
# Aave-only and Aave/Morpho combined:
FOUNDRY_PROFILE=fork forge test --root contracts --offline \
  --fork-url "$BASE_RPC" --fork-block-number "$BASE_BLOCK" \
  --match-contract 'Aave.*ForkTest' -vv
```

All seven fork tests passed at the reference block on Foundry 1.7.1.
The Aave-only test deposits synthetic local USDC, supplies 50, recalls 10,
pays a holder withdrawal, and advances local time seven days in a separate
test call; the combined test supplies 40 USDC to each of Aave and Morpho V2.
The Aave-only NAV increases from 89.999999 to 90.027660 USDC on the fork,
and combined NAV from 99.999998 to 100.060208 USDC, with unchanged scaled
aToken units/external shares/rUSDC supply. Actual income is zero; frozen-state
time travel is not a forecast. Never broadcast to BASE_RPC.

### Aave manual deployment/configuration on an isolated local fork

Use the loopback RPC wrappers in the manual procedure, not a live endpoint.
Deploy the managed vault and Treasury Manager first; deploy
`adapters/AaveV3YieldAdapter.sol:AaveV3YieldAdapter` with
`(asset, manager, pool, aToken)` constructor arguments. Verify the pool and
aToken addresses against the [Aave adapter specification](adapters/AAVE-V3.md),
including current proxy implementations and reserve configuration.
The contract uses a six-decimal asset, modern Origin virtual-balance and
reserve interfaces, and no stable debt. Check identities and limits:

```sh
# A is the newly deployed adapter. POOL and ATOKEN are the external contracts.
call "$POOL" 'getReserveAToken(address)(address)' "$TOKEN"
call "$POOL" 'getVirtualUnderlyingBalance(address)(uint128)' "$TOKEN"
call "$A" 'pool()(address)'
call "$A" 'aToken()(address)'
call "$A" 'asset()(address)'
call "$A" 'vault()(address)'
call "$A" 'positionScaledBalance()(uint256)'
call "$A" 'totalAssets()(uint256)'
call "$A" 'maxDeposit()(uint256)'
call "$A" 'maxWithdraw()(uint256)'
call "$POOL" 'getUserConfiguration(address)(uint256)' "$A"
```

Register an empty adapter through the managed vault's configuration and
fund the manager with synthetic fork USDC. The existing `adjustTreasuryPosition`
operator path supports exact underlying movements with rounding drift at most
two raw units per call. Check post-supply user configuration: borrowing bits
and the supplied reserve collateral bit must be clear. Use manager idle
recovery to position cash before holder exits if strict liquidation would
incur rounding drift. Monitor AaveSupplied/AaveWithdrawn, manager
PositionAdjusted and the usual share events. Review status changes, caps,
liquidity, implementation upgrades, index/accounting discrepancies, governance
and reserve health before any future live integration. No production action
or investment advice is implied by these instructions.

## Base Spark fork research (0.40.0)

See the [Spark adapter specification](adapters/SPARK.md) for verified fixture
addresses, interface and risk assumptions. Run only on a disposable fork:

```sh
make test-contracts
forge test --root contracts --offline --fuzz-runs 4096
export BASE_RPC=https://mainnet.base.org
export BASE_BLOCK=77975036
FOUNDRY_PROFILE=fork forge test --root contracts --offline \
  --fork-url "$BASE_RPC" --fork-block-number "$BASE_BLOCK" -vv
# Spark-only and combined Spark/Aave/Morpho test suites:
FOUNDRY_PROFILE=fork forge test --root contracts --offline \
  --fork-url "$BASE_RPC" --fork-block-number "$BASE_BLOCK" \
  --match-path 'fork-test/SparkFork.t.sol' -vv
```

The public RPC is read-only. The tests create USDC locally; no real funding,
keys or broadcasts. For a manually configured disposable Anvil fork, follow
the V1 procedure above with the Spark constructor:
`adapters/SparkYieldAdapter.sol:SparkYieldAdapter`
and arguments `(USDC, MANAGER, SUSDC)`. Check chain and proxy identity
before local deployment; never broadcast to the public RPC.
Use the fork's local RPC for subsequent calls:

```sh
SUSDC=0x3128a0F7f0ea68E7B7c9B00AFa7E41045828e858
# S is the locally deployed SparkYieldAdapter address; RPC is local.
cast call --rpc-url "$RPC" "$S" 'spark()(address)'
cast call --rpc-url "$RPC" "$S" 'asset()(address)'
cast call --rpc-url "$RPC" "$S" 'vault()(address)'
cast call --rpc-url "$RPC" "$S" 'positionShares()(uint256)'
cast call --rpc-url "$RPC" "$S" 'totalAssets()(uint256)'
cast call --rpc-url "$RPC" "$S" 'maxDeposit()(uint256)'
cast call --rpc-url "$RPC" "$S" 'maxWithdraw()(uint256)'
cast call --rpc-url "$RPC" "$SUSDC" 'psm()(address)'
cast call --rpc-url "$RPC" "$SUSDC" 'rateProvider()(address)'
```

Use the managed vault to register the empty adapter, set weight/cap and
fund manager. The combined fixture uses 30% target per protocol and 10%
manager cash target, with 29 USDC invested each from synthetic 100 USDC
to leave target headroom for rounding. This is only a test configuration,
not an allocation recommendation. Check the quotes before adjusting;
`adjustTreasuryPosition` may tolerate at most two raw USDC units.
Recall liquidity to manager idle before `recoverTreasuryIdle` and an exact
holder exit. Check SparkDeposited/SparkWithdrawn, PositionAdjusted,
allowances and aggregate NAV. No automatic keeper or production deployment.

## Base Compound V3 fork research (0.41.0)

See the [Compound adapter specification](adapters/COMPOUND-V3.md) for
verified fixture addresses, interface, debt guards and risk assumptions.
Run only on a disposable fork:

```sh
make test-contracts
forge test --root contracts --offline --fuzz-runs 4096
export BASE_RPC=https://mainnet.base.org
export BASE_BLOCK=77975036
FOUNDRY_PROFILE=fork forge test --root contracts --offline \
  --fork-url "$BASE_RPC" --fork-block-number "$BASE_BLOCK" -vv
# Compound-only and combined four-protocol tests:
FOUNDRY_PROFILE=fork forge test --root contracts --offline \
  --fork-url "$BASE_RPC" --fork-block-number "$BASE_BLOCK" \
  --match-path 'fork-test/CompoundV3Fork.t.sol' -vv
```

RPC is read-only. The tests create synthetic local USDC, never broadcast.
For a manually configured disposable Anvil fork, follow the V1 procedure
above using `adapters/CompoundV3YieldAdapter.sol:CompoundV3YieldAdapter`
and arguments `(USDC, MANAGER, COMET)`. Verify base token, chain,
implementation and extension delegate before deployment. Check the
locally deployed adapter C via the local RPC:

```sh
COMET=0xb125E6687d4313864e53df431d5425969c15Eb2F
cast call --rpc-url "$RPC" "$C" 'comet()(address)'
cast call --rpc-url "$RPC" "$C" 'asset()(address)'
cast call --rpc-url "$RPC" "$C" 'vault()(address)'
cast call --rpc-url "$RPC" "$C" 'positionPrincipal()(uint256)'
cast call --rpc-url "$RPC" "$C" 'totalAssets()(uint256)'
cast call --rpc-url "$RPC" "$C" 'maxDeposit()(uint256)'
cast call --rpc-url "$RPC" "$C" 'maxWithdraw()(uint256)'
cast call --rpc-url "$RPC" "$COMET" 'baseToken()(address)'
cast call --rpc-url "$RPC" "$COMET" 'borrowBalanceOf(address)(uint256)' "$C"
cast call --rpc-url "$RPC" "$COMET" 'userBasic(address)(int104,uint64,uint64,uint16,uint8)' "$C"
cast call --rpc-url "$RPC" "$COMET" 'isSupplyPaused()(bool)'
cast call --rpc-url "$RPC" "$COMET" 'isWithdrawPaused()(bool)'
```

Register the empty adapter via the vault operator, configure weights and
caps and fund manager. The four-protocol fork fixture uses 22.5% target
for each protocol and 10% manager cash; each allocation actually invests
22 USDC from synthetic 100 USDC to allow raw-unit rounding headroom.
This is a test configuration only. Verify no debt and no negative principal.
Use the existing explicit adjustment with at most two raw asset units
of drift where needed. Confirm capacity/target and liquidity before supply
and exit. Recall liquidity to manager idle before `recoverTreasuryIdle`
and an exact holder exit. Monitor CompoundSupplied/CompoundWithdrawn,
PositionAdjusted, residual allowance, NAV and principal; reconcile each
position. Pause new investment if market configuration or quotes change;
recall only available liquidity. Never attempt to borrow or add collateral
to circumvent a liquidity restriction.

## Base Fluid fork research (0.42.0)

See the [Fluid adapter specification](adapters/FLUID.md) for verified fixture,
minimum deposit, pause layout and shared liquidity constraints. Run only on
a disposable fork:

```sh
make test-contracts
forge test --root contracts --offline --fuzz-runs 4096
export BASE_RPC=https://mainnet.base.org
export BASE_BLOCK=77975036
FOUNDRY_PROFILE=fork forge test --root contracts --offline \
  --fork-url "$BASE_RPC" --fork-block-number "$BASE_BLOCK" -vv
# Fluid-only and five-protocol combined tests:
FOUNDRY_PROFILE=fork forge test --root contracts --offline \
  --fork-url "$BASE_RPC" --fork-block-number "$BASE_BLOCK" \
  --match-path 'fork-test/FluidFork.t.sol' -vv
```

RPC is read-only. Tests credit synthetic local USDC, never broadcast.
For a manually configured disposable Anvil fork, follow the V1 procedure
above using `adapters/FluidYieldAdapter.sol:FluidYieldAdapter` and arguments
`(USDC, MANAGER, FUSDC, LIQUIDITY)`. Verify chain, token, fToken and
Liquidity configuration/module layout first. Use the local RPC only:

```sh
FUSDC=0xf42f5795D9ac7e9D757dB633D693cD548Cfd9169
LIQUIDITY=0x52Aa899454998Be5b000Ad077a46Bbe360F4e497
# F is the locally deployed adapter.
cast call --rpc-url "$RPC" "$F" 'fluid()(address)'
cast call --rpc-url "$RPC" "$F" 'liquidity()(address)'
cast call --rpc-url "$RPC" "$F" 'asset()(address)'
cast call --rpc-url "$RPC" "$F" 'vault()(address)'
cast call --rpc-url "$RPC" "$F" 'positionShares()(uint256)'
cast call --rpc-url "$RPC" "$F" 'totalAssets()(uint256)'
cast call --rpc-url "$RPC" "$F" 'minimumDeposit()(uint256)'
cast call --rpc-url "$RPC" "$F" 'maxDeposit()(uint256)'
cast call --rpc-url "$RPC" "$F" 'maxWithdraw()(uint256)'
cast call --rpc-url "$RPC" "$FUSDC" 'getData()(address,address,address,address,address,bool,uint256,uint256,uint256)'
```

Register the empty adapter via the vault operator, configure weights and
caps and fund manager. The five-protocol test uses 18% target for each
protocol and 10% manager cash; each allocation actually invests 17 USDC
from synthetic 100 USDC to allow raw-unit rounding headroom.
This is a test configuration only. Confirm sufficient capacity, minimum,
target and liquidity. Use bounded adjustment up to two raw asset units
where necessary. Recall to manager idle before `recoverTreasuryIdle`
and an exact holder exit. Monitor FluidDeposited/FluidWithdrawn,
PositionAdjusted, residual allowance, NAV and shared cash. Since 0.43.0 a below-minimum automatic allocation is left idle;
explicit below-minimum investment reverts. Pause new investment if the
module layout, rate or liquidity changes unexpectedly. Consolidation and
hardening precede further protocol integrations or deployment.

## Consolidation testing and operation (0.43.0)

See [consolidation findings and remaining risks](CONSOLIDATION.md).
Recompile/redeploy all adapters and manager together: the ABI adds
`minimumDeposit()` and `liquidityGroup()`. Do not mix old deployments.
No live migration or deployment is provided.

```sh
make test-contracts
forge test --root contracts --offline --fuzz-runs 4096
forge test --root contracts --offline --match-path test/TreasuryInvariant.t.sol -vv
# Optional longer stateful campaign:
FOUNDRY_INVARIANT_RUNS=256 FOUNDRY_INVARIANT_DEPTH=128 \
  forge test --root contracts --offline --match-path test/TreasuryInvariant.t.sol
```

By default the stateful test uses 128 sequences of 64 actions; unexpected
reverts are fatal. Check protocol-specific limits before explicit adjustment.
Read the locally deployed adapter's `minimumDeposit()(uint256)`,
`maxDeposit()(uint256)`, `liquidityGroup()(bytes32)`,
`maxWithdraw()(uint256)` and the manager snapshot. The largest quote per
group, not the sum, participates in automatic recalls. To access other
same-group positions, explicitly recall and recover known idle under the
existing rules and reconcile NAV. No automatic bypass for rounding or
failed quotes. Verify all failed and successful operations remain atomic.

## Treasury Observatory and incident controls (0.44.0)

Recompile and redeploy the managed vault, manager, and every adapter together.
The Solidity compiler stays pinned at 0.8.24; optimization is enabled with
200 runs to keep deployed code within EIP-170. Use `forge build --root contracts --sizes`
and verify the actual artifact before deployment. No live migration is provided.

Governance is the immutable `operator()`. By default it is also the executor
and guardian is disabled. Assign distinct reviewed authorities **before binding
or while paused**. A zero executor or guardian disables that role. Governance
itself is not transferable in this prototype; use a reviewed governance
contract for any future production design, not an unreviewed EOA.

| Operation | Governance | Execution operator | Guardian | Holder |
| --- | --- | --- | --- | --- |
| Bind/configure and assign roles | Yes | No | No | No |
| Pause | Yes | No | Yes | No |
| Unpause after canonical quotes work | Yes | No | No | No |
| Fund, rebalance, adjust investment while active | Only if executor | Yes | No | No |
| Explicit bounded exit adjustment | If paused or executor | Yes | No | No |
| Recall exact quoted liquidity | Yes | Yes | No | No |
| Recover known manager idle to vault | Yes | Yes | Only paused | No |
| Deposit/mint or withdraw/redeem | As holder | As holder | As holder | ERC-4626 rules |

On disposable Anvil only, with ACCOUNT the governance address and using the
previous send/call helpers, choose distinct unlocked test accounts EXECUTOR
and GUARDIAN. A local demo already bound the treasury, so pause first:

```sh
send "$VAULT" 'setPaused(bool)' true
send "$VAULT" 'setExecutionOperator(address)' "$EXECUTOR"
send "$VAULT" 'setGuardian(address)' "$GUARDIAN"
call "$VAULT" 'executionOperator()(address)'
call "$VAULT" 'guardian()(address)'
send "$VAULT" 'setPaused(bool)' false
# Guardian incident example (local test account only):
cast send --rpc-url "$RPC" --from "$GUARDIAN" --unlocked "$VAULT" 'setPaused(bool)' true
# Check manager's actual idle balance before requesting a recovery:
call "$TOKEN" 'balanceOf(address)(uint256)' "$MANAGER"
# AMOUNT is a reviewed amount no larger than observed idle cash:
cast send --rpc-url "$RPC" --from "$GUARDIAN" --unlocked "$VAULT" 'recoverTreasuryIdle(uint256)' "$AMOUNT"
```

Pause stops issuance and investment; exact exits remain subject to current
NAV and liquidity. If NAV is unavailable, issuance and redemption fail closed.
Known idle recovery is not a payout: the recipient is always the bound vault.
Do not force-remove zero-NAV positions with residual claims or burn their
claims. Retire only when NAV and all external units are zero. No emergency
arbitrary asset rescue, stale pricing, timelock or complete shutdown/migration
procedure is implemented. Investigate protocol faults and reconcile before
unpausing; availability of quotes alone does not establish safety.

Deploy `observatory/TreasuryObservatory.sol:TreasuryObservatory` with the bound
vault as sole constructor argument (the local demo includes this step).
See [Treasury Observatory](observatory/README.md) for all fields, validity bits,
units and read-only JSON client. Persist block-consistent snapshots externally
for future historical analytics; no APR or yield forecast is implied.

## Local checked Ledger deposits and exits (0.47.0)

Restart a disposable non-forked Anvil chain on port 18545 and rerun the
local demo, which deploys the updated vault. Do not mix the former vault
with the new transaction interface. Use `checkedOperationsVersion()` to
verify the new entry points. Fund a **local-only** research address using
`bash contracts/script/local-fund-ledger.sh "$LEDGER_ADDRESS" "$TOKEN" "$VAULT"`.
The script sets the local native balance to one test ETH and mints 100 mock
USDC. Check the [dashboard operating guide](../treasury-observatory/README.md)
for exact approval, checked deposit/redeem, separate signature and local
broadcast. Reject blind signing; hardware Clear Signing is not validated.
