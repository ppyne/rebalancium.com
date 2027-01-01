# Treasury Observatory (0.44.0)

**Research only.** A stateless on-chain read contract plus a read-only JSON
client. Not a keeper, price oracle, historical database, investment product,
or production readiness assertion.

## Deployment and use

Deploy a coherent 0.44.0 vault, manager and adapters and bind the manager
first (see [operations](../OPERATIONS.md)). The Observatory constructor takes
the managed vault address, checks the bound manager's identity and underlying,
and permanently binds to both. Verify source/bytecode and all addresses
independently. No owner, permissions, approvals, funds, or configuration
transactions are needed. Do not send assets to this contract.

On the disposable Anvil chain, run the existing local demo; it now deploys
the Observatory and prints its address and a JSON snapshot:

```sh
# terminal 1
anvil --host 127.0.0.1 --port 18545
# terminal 2 (repository root)
export PATH="$HOME/.foundry/bin:$PATH"
bash contracts/script/local-treasury-demo.sh
export RPC=http://127.0.0.1:18545
export OBSERVATORY=... # address printed by demo
python3 contracts/script/treasury-observe.py --rpc-url "$RPC" --observatory "$OBSERVATORY"
# Optionally pin a specific block:
python3 contracts/script/treasury-observe.py --rpc-url "$RPC" --observatory "$OBSERVATORY" --block 25
```

The example block must exist after deployment. The JSON client uses Python 3
standard library and Foundry cast; it resolves the block before eth_call.
It never performs a transaction or requests a signature. The on-chain
`observe()` view returns `(Overview, Position[])` within the same EVM call.
Use the generated ABI as the interface authority. Raw integers in JSON
are decimal strings to avoid JavaScript precision loss; absent quote
fields are null. Addresses and group identifiers are hex strings.
For durable archival, record chain ID, verified deployment address and
block hash in addition to block number; choose a finalized block where
appropriate, and account for reorganizations. The script does not retain
history or validate deployment bytecode automatically.

## Accounting and units

- Underlying quantities: raw USDC, six decimals (1 USDC = 1,000,000).
- rUSDC total shares: 18 decimals; oneShareValue is the canonical
  `convertToAssets(1e18)`, including ERC-4626 rounding.
- NAV = vault idle + manager idle + all registered position NAVs.
- Manager target and actual position weights use manager NAV, not vault
  NAV; weights are basis points (10,000 = 100%). At zero manager NAV,
  actual position weights are unavailable. Targets include configured caps.
- Position liquidity is the adapter's own quote; automaticLiquidity is the
  selected contribution to grouped automatic recall. For each group only the
  largest conservative quote counts (first registered on ties). Cash at both
  vault and manager counts independently. Automatic liquidity is a
  conservative current quote, not an assurance of a successful future exit.
- External units are protocol-specific: ERC-4626 shares, Aave scaled
  balance, Compound principal; never sum these values or treat as USDC.
  hasPosition also covers idle balances and NAV. A position with zero
  rounded NAV can still own claims and must stay registered.
- Lifetime manager-mediated supplied and recalled amounts track successful
  underlying movement by adapter address. P/L = current NAV + recalled -
  supplied. Signed magnitude avoids signed overflow. Includes gains, losses,
  donations, and execution rounding, not merely accrued lending interest.
  Flow counters are retained on retirement, but retired adapters are not
  included in the active array. Direct donations are not recorded as supply.
  Historical per-deployment holder returns, APR/APY, risk scores, incentives
  and time-weighted/personal performance are not implemented.

## Availability masks

Always check status before using a value. The Solidity ABI returns zeros
for unavailable fields; they must never be treated as observed zeros.
The JSON client maps unavailable fields to null.

| Overview bit | Valid field(s) |
| --- | --- |
| 1 | managerNAV, idleTarget |
| 2 | vaultNAV |
| 4 | availableLiquidity |
| 8 | oneShareValue |
| 16 | all automaticLiquidity contributions |

| Position bit | Valid field(s) |
| --- | --- |
| 1 | nav |
| 2 | liquid |
| 4 | maxDeposit |
| 8 | minimumDeposit |
| 16 | liquidityGroup |
| 32 | externalUnits |
| 64 | hasPosition |
| 128 | pnlNonnegative, pnlMagnitude |
| 256 | targetAssets |
| 512 | currentWeightBps |

Healthy nonzero-NAV observation: overview 31; each fully available position
1023. A zero total manager NAV can legitimately clear bit 512. Known idle,
flows and configuration remain observable during an ordinary quote failure.
The full NAV, share price and liquidity use the canonical vault/manager
functions, not a reconstruction that silently excludes failed positions.
Do not use a partial snapshot for pricing, trade execution or allocation.
Observations during accounting are rejected. An underlying token failure,
RPC outage, unexpected ABI, or out-of-gas can still fail the entire call;
report it as unavailable rather than stale or zero.

## Incident monitoring

Compare complete snapshots, track configurationNonce and role addresses,
check NAV reconciliation, actual versus target weights, liquidity versus NAV,
unexpected external claims, and P/L changes. When valuation fails, stop
automated execution and investigate. The guardian may pause and recover
known manager idle only to the same vault; no holder payout using unknown
NAV. Governance alone can unpause after quotes recover. See operations
for the role matrix and recovery constraints. Never expose signing credentials
to this read-only client.
