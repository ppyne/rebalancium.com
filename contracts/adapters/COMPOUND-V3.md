# Compound V3 (Comet) USDC adapter (0.41.0)

**Local/fork research only.** No real funds, public deployment, borrowing,
reward claims, leverage, production-readiness guarantee or investment offer.
This adapter supplies the six-decimal base asset of a reviewed Comet market,
not collateral, Compound V2 cTokens or another Comet base asset.

## Base fixture

Chain ID 8453, fork block 77975036. Observed through read-only RPC at that block.

| Component | Address |
| --- | --- |
| Native USDC (6 decimals) | `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913` |
| Compound V3 USDC market (Comet proxy) | `0xb125E6687d4313864e53df431d5425969c15Eb2F` |
| ERC-1967 implementation at fixture block | `0xb6ef22a5d7c3214c767b39213556e11e46ff8f3e` |

Sources: [Compound Base USDC deployment registry](https://github.com/compound-finance/comet/blob/main/deployments/base/usdc/roots.json),
[Comet implementation model](https://github.com/compound-finance/comet/blob/main/contracts/CometWithExtendedAssetList.sol),
[Compound III documentation](https://docs.compound.finance/).
The fixture has a base index scale of 10^15, six-decimal base asset and
unpaused supply/withdrawal. Verify the actual implementation and extension
delegate and market configuration before use; upstream main can change.

## Contract and accounting

Deploy `adapters/CompoundV3YieldAdapter.sol:CompoundV3YieldAdapter`
with `(asset, manager, comet)` after the managed vault and manager have
been deployed and bound. Immutable `asset()`, `vault()` (manager) and
`comet()` identify the position. The adapter checks distinct contract
addresses, matching base token, six decimals and expected base index scale.
It does not authenticate future upgrades.

Comet maintains a signed indexed account principal. For a positive supply
position the protocol's `balanceOf(adapter)` returns accrued USDC, not
the unchanging principal or an ERC-4626 share count. Adapter NAV is:

```
USDC.balanceOf(adapter) + comet.balanceOf(adapter)
```

`positionPrincipal()` exposes the actual nonnegative account principal.
No separate rewards or collateral value is added to NAV. The manager
counts this value only once. The nominal claim is not a guarantee of
realizable backing.

- No invocation of collateral supply, delegation, transfer, reward or
  arbitrary-recipient methods. Comet uses the same base withdrawal method
  for withdrawal and borrowing, so check the signed principal and
  `borrowBalanceOf(adapter)` before and after each operation, and
  explicitly forbid withdrawals beyond the actual positive claim.
  This remains true even if collateral is sent by someone else; unsolicited
  collateral is not valued or recoverable through the adapter.
- Capacity: base supply has no collateral supply cap. Check supply pause
  and conservative raw-unit headroom in the signed 104-bit account principal
  and unsigned 104-bit aggregate supply principal, at a base supply index
  no smaller than its scale. This is a conservative upper bound, not a
  guarantee that all amounts are executable; protocol/index overflow,
  rounding, token policy or governance can still cause a revert.
- Liquidity: idle adapter USDC plus the smaller of the actual positive
  claim and physical USDC held at Comet. If withdrawals are paused, only
  idle adapter USDC is available. Supply and withdrawal pauses are separate.
- Deposit/withdraw only through the manager. Approve exactly the supply
  amount and reset afterward. Verify exact underlying cash movement,
  positive principal changes in the correct direction and nominal value
  drift of at most two raw asset units. A positive supply that gains no
  principal is rejected. Out-of-bound drift, unexpected principal or
  negative debt reverts atomically.
- The manager and vault strict ordinary-operation NAV policy is unchanged.
  Use the existing explicit `adjustTreasuryPosition(index, assets, invest, maxDrift)`
  only for reviewed rounding up to two raw USDC units per operation;
  no general slippage allowance. If larger drift occurs, stop.
- Events: `CompoundSupplied(assets, principalIncrease)`,
  `CompoundWithdrawn(assets, principalDecrease)` plus base adapter and
  manager events.

## Verification and operator workflow

See [operations](../OPERATIONS.md#base-compound-v3-fork-research-0410).
Register an empty adapter through the managed vault operator, configure
weight and cap, fund with synthetic fork USDC and check entry capacity
and target headroom before allocation. On exit check liquidity, recall
with bounded adjustment if needed, recover idle to the vault, and perform
a normal exact holder withdrawal.

Nine local tests include one fuzz test covering index rounding, actual
cash and NAV, independent pause flags, capacity, identity, authorization,
negative principal (even when rounded debt is zero), and atomic rollback.
The test double is not a full Comet implementation. Two Base fork tests
exercise actual Compound alone and Compound/Spark/Aave/Morpho V2 combined.
Seven-day local time warps changed NAV from 89.999998 to 90.023057 USDC
and 99.999996 to 100.061537 USDC respectively; holder supply stayed fixed,
principal persisted, subsequent exact withdrawals succeeded and Compound
debt remained zero. These are historical simulations, not earned money
or expected future yields.

Monitor implementation and extension upgrades, governor/pause guardian,
market utilization, liquidity, index and supply claim, collateral and
borrower health, bad debt, depegs and USDC restrictions. A positive claim
can be illiquid or impaired. Rewards are excluded. Protocols can have
correlated exposures despite diversification. No keeper, dynamic weights,
production governance or independent audit in this release.
