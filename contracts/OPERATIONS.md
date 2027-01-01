# Contract deployment and operations (0.36.0)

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
| `ManagedRUSDCVault` | `(asset, operator)` | ERC-4626 shares and integrated NAV; immutable operator |
| `TreasuryManager` | `(asset, managedVault)` | Fixed allocation registry, idle liquidity and NAV; only vault may mutate |
| `IYieldAdapter` | none | Interface, not deployable |
| `BaseYieldAdapter` | `(asset, manager)` | Abstract exact-transfer adapter, not deployable |
| `MockYieldAdapter` | `(asset, manager)` | Test position; deploy three instances; deployer is simulator |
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
needed. The script deploys the complete inventory of concrete contracts,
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
  Cash is used first; remaining shortfall is withdrawn in registry order.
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

This version is a test-only accounting and execution model; simulated gains
are token minting, not interest. There is no live Base asset, Morpho/Aave/etc.
adapter, oracle, strategy keeper, dashboard integration or migration.
Before any live deployment: verify network and asset identity, implement
and review real adapter valuation and liquidity semantics, slippage/rounding
and asynchronous exits, operator rotation/multisig/governance, independent
audit, fork and invariant testing, deployment verification, monitoring,
emergency policy and applicable regulatory requirements. Never deploy mocks
with actual assets or treat this runbook as live deployment authorization.
