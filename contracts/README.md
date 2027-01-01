# Rebalancium smart contracts (0.47.0)

**Local research prototype only. No live deployment, lending, actual yield,
third-party capital or investment offering.** The managed vault aggregates its cash and treasury positions in local and fork tests.
See the [deployment and operations runbook](OPERATIONS.md). Do not send real funds.

## Three distinct contracts

| Contract | Meaning | Decimals | Transferable | Redeemable |
| --- | --- | --- | --- | --- |
| `RUSDC.sol` | Personal external reserve bookkeeping | 6 | No | No |
| `RUSDCVault.sol` | Standalone ERC-4626 reference, idle underlying only | 18 | Yes | According to vault accounting |
| `ManagedRUSDCVault.sol` | Integrated ERC-4626 treasury shares | 18 | Yes | Subject to NAV and liquidity |

All three use the ticker `rUSDC`. Always distinguish by chain ID and contract
address, never by symbol. The dashboard's existing reserve registration only
supports the bookkeeping token. Neither ERC-4626 vault is integrated into the dashboard.

## Accounting

The vault inherits OpenZeppelin Contracts 5.4.0 (MIT) `ERC4626` and `ERC20`
using Solidity 0.8.24. At deployment its underlying asset must be a contract
with six decimals. A future deployment must separately verify that it is the
intended native USDC contract on the selected network; the decimal check does
not authenticate a token. Only trusted, conventional ERC-20 behavior is in
scope; rebasing, fee-on-transfer and callback-enabled assets are unsupported.

- Initial ratio: one whole USDC (10^6 raw units) buys one whole rUSDC share
  (10^18 raw units).
- `deposit(assets, receiver)` and `mint(shares, receiver)` require the caller
  to approve the underlying asset to the vault first.
- `withdraw(assets, receiver, owner)` and `redeem(shares, receiver, owner)` burn
  shares. A third party needs a sufficient share allowance.
- In the standalone vault, `totalAssets()` is its actual underlying token balance; `totalSupply()`
  is the outstanding share supply. Use `convertToAssets`, `convertToShares`,
  `preview*` and `max*` for estimates rather than assuming a fixed exchange rate.
- Gains and losses change the amount of assets each share can redeem, not the
  number of shares held. There is no owner-only mint, asset rescue, strategy
  manager, proxy, upgrade authority, management fee or lending integration.
  The [separate adapter research layer](adapters/README.md) is not connected
  to this vault.

The 12-decimal offset uses OpenZeppelin's virtual asset/share accounting:

```
shares = assets * (totalSupply + 10^12) / (totalAssets + 1)
assets = shares * (totalAssets + 1) / (totalSupply + 10^12)
```

The denominators/numerators use **raw integer units**. Deposits and redemptions
round down; mint and withdraw round up in the direction protecting the vault.
A positive deposit yielding zero shares reverts. The offset makes inflation
attacks more expensive, not impossible. Donations can change the exchange
rate directly; NAV is not a safe standalone price oracle. Virtual accounting
can leave minimal residual assets and affect exit-order fairness after losses.
A redemption of worthless or extremely small share amounts may return zero
assets. Preview results can change before inclusion; a future execution layer
must enforce user-defined slippage bounds. No guarantee of liquidity, principal
or yield is made. USDC itself may be frozen or lose value.

Example: a 100-USDC deposit initially issues 100 rUSDC. A simulated gain of 10
USDC increases `totalAssets()` to 110 USDC while the holder still has 100 rUSDC.
Redeeming that entire holding would return 109.999999 USDC under the virtual
asset/share formula; one micro-USDC remains. This is a local example, not a
promised rate or an actual lending return.

## Local testing with Foundry

Install [Foundry](https://getfoundry.sh/) using the official installation
instructions. This milestone was tested with Forge 1.7.1 (commit
`4072e48705af9d93e3c0f6e29e93b5e9a40caed8`). The compiler is pinned to
native Solidity 0.8.24 in `foundry.toml`, with EVM Paris and the optimizer
disabled, as before. Forge downloads the compiler on first use if needed.

From the repository root:

```sh
git submodule update --init contracts/lib/openzeppelin-contracts
make test-contracts
```

The only source dependency is OpenZeppelin Contracts 5.4.0, pinned as a Git
submodule at commit `c64a1edb67b6e3f4a15cca8909c9482ad33a02b0`. Do not
use `git submodule update --remote` to upgrade it implicitly. Existing source paths are preserved. The compilation entry point imports
the contracts from their original paths without redeclaring them.

After the compiler and dependencies are installed, run offline if desired:

```sh
forge test --root contracts --offline
forge test --root contracts --offline --match-contract RUSDCVaultTest
```

Forge executes the tests directly in its local EVM. Anvil is not required;
no RPC endpoint, real keys, external accounts, signing or broadcasting are
used. No npm, Ganache, solc-js or ethers.js dependencies are needed for contract
testing. The C++/Python toolchain remains independent. When upgrading an old
checkout, the obsolete `contracts/node_modules/` directory can be removed
manually after confirming it contains only generated dependencies.

The mock's mint/burn functions are intentionally unrestricted to model gains
and losses and must never be deployed as real USDC. The suite has three legacy
bookkeeping tests and eight deterministic vault scenarios covering metadata,
permissions, events, all four ERC-4626 operations, transfers, gains, losses,
rounding and donation attacks. Two additional bounded fuzz tests verify
conservation of assets and share accounting (512 runs per test, fixed seed).
The independent adapter suite adds 13 deterministic scenarios and two bounded
fuzz tests (512 runs each). The [Treasury Manager](treasury/README.md) adds 16 deterministic
scenarios and four bounded fuzz tests. The managed vault adds eight deterministic
scenarios and two fuzz tests. The Morpho V1 adapter adds seven tests including
one fuzz test. The V2 adapter adds eight tests including one fuzz test. The Aave adapter adds eleven tests including two fuzz tests. The Spark adapter adds seven tests including one fuzz test. The Compound adapter adds nine tests including one fuzz test. The Fluid adapter adds nine tests including one fuzz test. Consolidation adds five deterministic tests and one stateful invariant. Overall:
115 local tests including seventeen fuzz tests (512 runs per test by default;
69,632 expanded fuzz cases at 4,096 runs each) and 128 x 64 stateful handler
calls (8,192 calls). A separate opt-in Base fork profile is not
included in the offline count; all thirteen fork scenarios passed at block
77975036.
This is a bounded first invariant suite, not a security audit or an ERC-4626
conformance certification. Updating dependencies and reviewing native tools
remain necessary despite removing the npm dependency graph.

## Integrated managed vault

`ManagedRUSDCVault` extends the reference vault with a one-time treasury
binding and immutable governance (`operator()`); configurable execution and guardian roles. All ERC-4626 conversions and previews use:

```
totalAssets = vault idle + manager idle + sum(registered adapter NAV)
```

Manager NAV already includes its adapter positions; never add them twice.
Locked positions remain in NAV but cannot be withdrawn until liquid.
Deposits/mints issue shares at current NAV and stay as vault idle until the
operator explicitly funds the treasury. Moving or rebalancing assets neither
mints shares nor changes total NAV in this exact-transfer mock model.

| Method | Authority and semantics |
| --- | --- |
| `bindTreasury(manager)` | Operator, once before shares; verify empty matching manager |
| `configureTreasury(allocations,idleBps)` | Operator; replace permitted registry and targets |
| `fundTreasury(assets)` | Operator, unpaused; transfer vault idle with exact temporary approval |
| `rebalanceTreasury()` | Operator, unpaused; rebalance without changing aggregate NAV |
| `adjustTreasuryPosition(index,assets,invest,maxDrift)` | Operator; explicit raw-unit rounding adjustment (maximum 2); exits permitted paused |
| `recallTreasuryLiquidity(assets)` | Operator, including paused; recall exact liquid backing to vault |
| `recoverTreasuryIdle(assets)` | Operator, including failed quotes; recover known manager cash only |
| `setPaused(bool)` | Operator; blocks new issuance, funding and rebalance, not holder exits |
| `totalAssets()` | Aggregate NAV; reverts on unknown NAV or transient accounting |
| `availableLiquidity()` | Vault cash plus manager liquid backing |
| `maxWithdraw(owner)` / `maxRedeem(owner)` | Conservative limit from holder entitlement and liquid backing |
| `deposit/mint/withdraw/redeem` | Standard ERC-4626 holder operations, non-reentrant and exact-transfer checked |

Exits consume vault cash, manager cash, then the largest quoted position per
shared-liquidity group in registry order; unexpected execution failure reverts the entire
transaction. Quote failures intentionally make previews and NAV revert and
max methods return zero rather than accepting stale prices. This is an
availability tradeoff, not full ERC-4626 conformance. Zero-value share
redemptions can burn shares for zero assets; new issuance is blocked when
NAV is zero and shares remain outstanding. The 12-digit offset can leave
dust and affect loss allocation. The Morpho V1 adapter adds an explicit
operator-only rounding adjustment; normal shareholder operation remains strict.
General slippage bounds, keeper, operator rotation, upgrade, rescue receiver
and live deployment do not exist.
Adapters must be trusted, not merely ABI-compatible.

## Next steps / launch gates

See [VISION.md](../VISION.md), [adapter specification](adapters/README.md),
[manager specification](treasury/README.md) and [operating runbook](OPERATIONS.md).
See the [Morpho V1 adapter guide](adapters/MORPHO.md) for the first
protocol-specific adapter, rounding limits and opt-in fork tests. Morpho V2
now has a [dedicated V2 adapter](adapters/MORPHO-V2.md) with separate
capacity/gate/liquidity policy for reviewed Blue routes; dynamic optimization
comes later. Before real funds, review
accounting, liquidity, blocked transfers, slippage, adversarial behavior,
operator governance, emergency exit, monitoring and independent audit.
The included script deploys mocks only to disposable local Anvil.

Morpho V2 uses conservative independent capacity and liquidity calculations
rather than its zero ERC-4626 max functions. See the [V2 adapter specification](adapters/MORPHO-V2.md)
and [fork operations](OPERATIONS.md#base-v2-fork-research-0380).

The [Aave V3 adapter](adapters/AAVE-V3.md) supplies USDC without borrowing or
leverage and values actual indexed aToken balances, not ERC-4626 conversions.
It is tested alone and simultaneously with Morpho V2 on the Base fork.

The [Spark sUSDC adapter](adapters/SPARK.md) adds synchronous savings vault
shares and PSM-limited liquidity. Spark alone and three-protocol combined
NAV/exit are validated on the same Base fixture. No new manager privileges.

The [Compound V3 adapter](adapters/COMPOUND-V3.md) supplies native USDC as
Comet base asset and prices actual indexed supply claims. Signed principal
and debt guards prohibit borrowing. The four-protocol fork test verifies
aggregate NAV and exact holder exit without new manager authority.

The [Fluid fUSDC adapter](adapters/FLUID.md) validates share NAV and shared
Liquidity, minimum deposit, protocol pause checks and exact underlying
movements. Five protocol families are now validated together on Base.
Further adapters are deferred in favor of consolidation and hardening.

[Consolidation 0.43.0](CONSOLIDATION.md) adds known minimum-deposit bounds,
shared-liquidity-aware recall, a stateful test campaign and a remaining-risk
register. The new interface requires coherent redeployment; no live migration.

## Treasury Observatory (0.44.0)

The [read-only Observatory](observatory/README.md) is bound to the managed
vault and its manager and provides a block-consistent snapshot. Adapter
cash flows, claim units, target/actual weights, grouped liquidity and signed
cash-flow P/L are exposed with availability masks. No historical APY,
keeper or dashboard integration exists yet. The local demo also prints JSON.
See [operations](OPERATIONS.md) for separated roles and incident recovery.
All modified contracts require coherent redeployment; optimizer enabled (200 runs).

## Checked holder operations (0.47.0)

`depositChecked(assets,minShares,deadline)` deposits to its caller and
`redeemChecked(shares,minAssets,deadline)` redeems caller-owned shares to
its caller. Positive inputs and minimum output, absolute chain timestamp
and existing ERC-4626 rules are checked atomically; failed minimum reverts
all movement. Standard ERC-4626 functions are unchanged. The version marker
`checkedOperationsVersion()` returns 1. Redeploy coherently on disposable
Anvil; no migration or live deployment. See the [local transaction guide](../treasury-observatory/README.md).
