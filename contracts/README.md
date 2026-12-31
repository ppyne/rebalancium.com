# Rebalancium rUSDC accounting vault (0.33.0)

**Local research prototype only. No live deployment, lending, actual yield,
third-party capital or investment offering.** The current contract only holds
its underlying token and implements share accounting. Do not send real funds.

## Two separate instruments

| Contract | Meaning | Decimals | Transferable | Redeemable |
| --- | --- | --- | --- | --- |
| `RUSDC.sol` | Personal external reserve bookkeeping | 6 | No | No |
| `RUSDCVault.sol` | Experimental ERC-4626 shares backed by the underlying asset | 18 | Yes | According to vault accounting |

Both use the ticker `rUSDC`. Always distinguish by chain ID and contract
address, never by symbol. The dashboard's existing reserve registration only
supports the bookkeeping token. The new vault is not yet integrated.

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
- `totalAssets()` is the vault's actual underlying token balance; `totalSupply()`
  is the outstanding share supply. Use `convertToAssets`, `convertToShares`,
  `preview*` and `max*` for estimates rather than assuming a fixed exchange rate.
- Gains and losses change the amount of assets each share can redeem, not the
  number of shares held. There is no owner-only mint, asset rescue, strategy
  manager, proxy, upgrade authority, management fee or lending integration.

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

## Local testing

Use Node.js and npm. The following installs exact direct and locked transitive
dependencies and runs both the old bookkeeping tests and the new vault suite:

```sh
npm ci --prefix contracts --ignore-scripts --no-audit --no-fund
npm test --prefix contracts
```

From the repository root, `npm --prefix contracts run test:vault` runs only the
new tests. The C++/Python toolchain does not depend on these packages. The suite
compiles against EVM Paris with optimizer disabled, uses a disposable in-memory
Ganache chain with ephemeral addresses, and never opens an external RPC or
signs a real transaction. The mock's mint/burn functions are intentionally
unrestricted to model gains and losses and must never be deployed as real USDC.

Covered: asset validation and metadata, initial exchange rate, the four
ERC-4626 entry points and previews, asset/share balances and events, permissions,
transfers, multiple depositors and late deposits, simulated gains and losses,
rounding, first-depositor inflation scenario and zero-share rejection.
These tests are not a security audit or an ERC-4626 conformance certification.

## Next steps / launch gates

See [VISION.md](../VISION.md). The next phase is an adapter interface and mock
strategies, followed by verified protocol-specific adapters and configurable
fixed allocation targets; only later dynamic optimization. Before any real
funds, review accounting, liquidity, blocked transfers, slippage, adversarial
behavior, position caps, emergency exit, monitoring and independent audit.
No deployment script or mainnet addresses are included in this milestone.
