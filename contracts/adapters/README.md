# Yield adapter interface (0.44.0)

**Local research only.** The mock adapters can now be registered with the
[Treasury Manager](../treasury/README.md) bound to the managed vault.
The original `RUSDCVault.sol` holds idle assets only. The [Morpho V1/V1.1 adapter](MORPHO.md) is available for local/fork research;
no mainnet deployment exists. See [operations](../OPERATIONS.md).

## Separation of concerns

- `IYieldAdapter.sol`: single-asset, single-vault position contract interface.
- `BaseYieldAdapter.sol`: immutable asset and vault/controller identity;
  vault-only access, non-reentrant exact transfers and atomic failures.
- `../mocks/MockYieldAdapter.sol`: test-only balance-backed simulation;
  never use it with real assets. Its separate simulator can set a position cap,
  locked assets and fault-injection flags, not call vault-only withdrawals.

The bound vault/controller must be an already deployed, distinct contract.
This prevents accidental EOA binding, but does not authenticate its code.
Likewise, asset validation only checks that there is contract code at the
address. Future configuration must verify native USDC, chain ID, controller
identity and audited concrete adapter code. No adapter is upgradeable or
reconfigurable through this base. Do not rely on an interface alone as a
security boundary against a malicious concrete implementation.

## Contract interface

All quantities are unsigned integers in **underlying raw units** (six decimals
for intended native USDC). The adapter has no share token.

| Method | Meaning |
| --- | --- |
| `asset()` | Immutable underlying ERC-20 identity |
| `vault()` | Immutable calling contract and withdrawal destination |
| `totalAssets()` | Current underlying-denominated position value, including any idle assets inside this adapter |
| `minimumDeposit()` | Known nonzero minimum deposit lower bound (not an execution guarantee) |
| `liquidityGroup()` | Stable nonzero key for potentially shared exits |
| `maxDeposit()` | Additional protocol/adapter capacity, not vault balance or allowance |
| `maxWithdraw()` | Available underlying liquidity, capped by reported position value |
| `deposit(assets)` | Pull exactly `assets` from the vault using its allowance, then call investment hook |
| `withdraw(assets)` | Call divestment hook, return exactly `assets` to the vault or revert |

`deposit` and `withdraw` reject zero amounts, unauthorized callers and amounts
above quoted capacity/liquidity; deposits also reject amounts below the known minimum. Both use a reentrancy guard. Token movements
must have exact sender/receiver balance deltas; fee-on-transfer and unexpected
balance behavior are rejected. Rebasing or callback-enabled assets are out of
scope. Concrete protocol hooks must obey the same asset identity and return
funds to the adapter before the base transfers them to the bound vault. A
failed hook or transfer reverts the entire operation, not a partial payment.
There is no arbitrary receiver, rescue function, delegatecall or admin mint.

Quotes are snapshots, not guarantees. They may change or revert. Unavailable
or unreliable valuation is an error, never a zero NAV fallback; the calling
manager must fail closed on such errors. The base caps liquidity by reported
NAV and rejects a withdrawal if the adapter cannot deliver the requested
underlying. It cannot verify protocol-specific NAV, liquidity, loss or
slippage claims; those require individually reviewed concrete adapters and
manager-level checks. The manager must use bounded underlying allowances and
verify the exact asset, controller and authorized adapter identities.

## Test-only position model

The mock holds all its position assets as underlying ERC-20 tokens. Its NAV
is its actual token balance. `MockUSDC.mint(adapter, amount)` and
`MockUSDC.burn(adapter, amount)` model gains and losses. `lockedAssets` models
illiquidity without reducing NAV, so available liquidity is
`max(totalAssets - lockedAssets, 0)`. Withdrawing consumes that available
liquidity; locked assets remain. The simulator may change the lock to model
liquidity recovery. Additional capacity is `max(depositCap - totalAssets, 0)`.
A gain can exhaust the cap; a loss can make NAV smaller than the lock. The
investment/divestment fault flags deliberately leave quotes unchanged to
simulate execution failing after a quote. A separate quote-failure flag makes
valuations and capacity/liquidity views revert.

Example: a position worth 110 USDC with 80 USDC locked reports NAV 110 and
liquidity 30. A request to withdraw 31 USDC reverts without moving funds. An
exact withdrawal of 30 USDC leaves NAV 80 and liquidity zero. This is a local
simulation of a lending position, not an actual yield or guarantee.

## Treasury manager and next integration phase

The standalone [Treasury Manager](../treasury/README.md) introduced in 0.35.0
registers explicitly approved mock positions, counts idle cash plus each NAV
once, and uses fixed configurable capped weights with liquidity-limited
rebalancing and exact NAV checks. The managed vault now includes this NAV
and can recall available liquidity; the original accounting vault is still
idle-only. Production emergency policies, bounded execution slippage and
real protocol controls remain to be designed. Fixed configurable weights
come before dynamic optimization. Protocol-specific adapters will
need their own failure, rounding, authorization and liquidity tests; positive
NAV does not imply immediate redemption liquidity. No real assets or public
issuance until the relevant security and legal launch gates in
[the vision](../../VISION.md) are met.

## Local verification

From the repository root, after initializing the pinned OpenZeppelin Git
submodule and installing Forge 1.7.1/native Solidity 0.8.24:

```sh
make test-contracts
forge test --root contracts --offline --match-contract YieldAdapterTest
```

The adapter suite has 13 deterministic tests and two bounded fuzz tests with
512 runs each, including contract identity and access, allowance and events,
exact transfer deltas, reentrancy, independent positions, same-vault positions,
capacity, gains, partial and complete losses, locked liquidity, quote failures,
atomic execution reverts and conservation of backing. The mock contains no
real lending and is not included in production compilation roots. No real
RPC, wallet secrets or broadcasting are used. These are engineering tests,
not an independent audit or a complete invariant suite.

See [Morpho V1/V1.1](MORPHO.md) for the first concrete protocol adapter,
explicit rounding adjustment and fork profile. Morpho Vault V2 cannot use
the standard ERC-4626 max functions; do not register V2 with the V1 adapter.
The [separate Morpho V2 adapter](MORPHO-V2.md) uses reviewed Blue route
capacity, gates and liquidity; tested with both Steakhouse V2 fixtures.

[Aave V3](AAVE-V3.md) uses actual rebasing aToken balances rather than vault
shares. It adds supply-only integration with reserve/cap and real plus
virtual-liquidity controls; no borrowing, collateral strategy or rewards.

[Spark Savings V1 sUSDC](SPARK.md) uses actual ERC-4626 share balances and
protocol conversion quotes, PSM-limited capacity and liquidity, and
preview-bounded Spark overloads. No direct sUSDS custody or asynchronous
Spark Prime/V2 integration.

[Compound V3 Comet](COMPOUND-V3.md) uses actual accrued base-supply balance,
not vault shares. Positive signed principal, separate pause flags, physical
USDC liquidity and exact execution checks preserve a supply-only boundary.

[Fluid Lending fUSDC](FLUID.md) uses actual shares, shared Liquidity cash,
minimum deposit and pause-layout checks. Six protocol-specific adapter
contracts span five families (Morpho V1/V2, Aave, Spark, Compound, Fluid).
Consolidation and cross-adapter invariants come next.

[Consolidation 0.43.0](../CONSOLIDATION.md): the manager counts only the
largest exit quote in a liquidity group, while NAV counts every position.
Morpho and Spark use family-wide groups. Aave, Compound and Fluid use
pool/Comet/Liquidity addresses. Default group is the adapter address.
Fluid queries its significant minimum, Morpho and Spark preview one share;
other adapters use a one-raw-unit minimum lower bound. No claim that every
amount above the minimum is executable. New ABI requires redeployment.

## Residual claims (0.44.0)

`positionUnits()` returns actual external shares, Aave scaled balance, or
Compound principal (zero for cash-backed mocks). `hasPosition()` detects
external units, idle tokens or NAV; ordinary valuation failures are not
zero-value attestations. Never remove a registered adapter or register a
new one with residual claims, even if its rounded NAV is zero. External
units are not underlying USDC and are not additive across protocols.
