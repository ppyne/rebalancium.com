# Rebalancium rUSDC accounting vault (0.35.0)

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
use `git submodule update --remote` to upgrade it implicitly. The source
paths and contract code are unchanged. The compilation entry point imports
both contracts from their original paths without redeclaring them and the
abstract adapter interface/base.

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
fuzz tests (512 runs each). The separate [Treasury Manager](treasury/README.md) adds 16 deterministic
scenarios and four bounded fuzz tests. Overall: 48 tests including eight fuzz
tests (512 runs per test by default).
This is not a full invariant suite, a security audit or an ERC-4626
conformance certification. Updating dependencies and reviewing native tools
remain necessary despite removing the npm dependency graph.

## Next steps / launch gates

See [VISION.md](../VISION.md). The separate adapter interface, base and mock
position and fixed-weight [Treasury Manager](treasury/README.md) are implemented
for local tests only, disconnected from the accounting vault. The next phase is
integrated vault liquidity and redemption policy, followed by verified protocol-
specific adapters; only later dynamic optimization.
Before any real
funds, review accounting, liquidity, blocked transfers, slippage, adversarial
behavior, position caps, emergency exit, monitoring and independent audit.
No deployment script or mainnet addresses are included in this milestone.
