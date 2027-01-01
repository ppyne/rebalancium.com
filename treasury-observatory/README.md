# Treasury Observatory Dashboard 0.47.0

A standalone static browser application for TreasuryObservatory, with read-only public monitoring and optional local Anvil transaction research. No mandatory runtime npm package, framework, PHP or database server.
Optional locally bundled Ledger USB address verification remains read-only.
A separate local-only experimental transaction panel requires the 0.47.0 checked vault. It does not deploy contracts.
This is a research tool; no production launch or investment functionality.
The dashboard permanently displays its non-production status and a link
to the public GitHub repository. Keep this notice visible while experimental.

## Local operation (Mac / Linux)

1. Start Anvil on loopback in a separate terminal:

   ```sh
   anvil --host 127.0.0.1 --port 18545
   ```

2. From the repository root deploy the test contracts, if not already deployed:

   ```sh
   export PATH="$HOME/.foundry/bin:$PATH"
   bash contracts/script/local-treasury-demo.sh
   ```

   Copy the printed OBSERVATORY address. Never fund Anvil test accounts on
   a public blockchain. The demo uses mock tokens and disposable state.

3. Serve the dashboard directory through Apache or a temporary static server:

   ```sh
   python3 -m http.server 8080 --bind 127.0.0.1 --directory treasury-observatory
   ```

   Open http://127.0.0.1:8080/ in a browser. Enter the Observatory address,
   chain ID 31337 and RPC http://127.0.0.1:18545, then Connect.
   The 0.44.0 demo expects 900 USDC NAV, 420 USDC available liquidity and
   1.049999 USDC per rUSDC. The RPC must permit browser CORS requests;
   if necessary configure the node for the exact local origin or proxy
   the local RPC on the same origin. Do not expose Anvil on the internet.

## Ledger USB (optional)

Address verification from 0.46.0, available on localhost or HTTPS in a browser with WebHID
(e.g. a compatible desktop Chromium browser). Use your own device with
the Ethereum app installed, unlock it and open the Ethereum app. No Rabby,
MetaMask, seed phrase or private key is requested. Close competing wallet
applications if they hold the USB device. Use only a trusted local site.
This is experimental address verification, not signing or custody.

Build the optional static bundle with the pinned official Ledger Device
Management Kit, WebHID transport and Ethereum signer dependencies:

```sh
cd treasury-observatory/ledger
npm ci --ignore-scripts
npm audit --omit=dev
npm run build
cd ../..
```

The build produces vendor/ledger-readonly.mjs and its linked license
notice (both generated; not committed). Node/NPM are build-time only;
Apache never runs them. The 0.46.0 lockfile has explicit same-major
security overrides for ws, semver and uuid; the production audit was
clean after these overrides, which must be reviewed on updates. A clean
audit is not a hardware or application security review. No CDN scripts.
Do not install the optional bundle onto a public host before review.

Reload the dashboard, enter your exact Ethereum BIP44 derivation path
(default m/44'/60'/0'/0/0; supported Ethereum account or legacy paths
may differ from those used by Ledger Live/Rabby). Click Connect Ledger USB,
select your device, then compare and confirm the address on the device.
The SDK may show the Ethereum network for address verification; the same
EVM address is used on Base. The application requests only an address
with checkOnDevice enabled, no signature and no chain code; it releases
the device session afterwards. If a picker stays open during cancellation,
close the browser picker manually. The app attempts to cancel and
release its session; USB/SDK errors may require unplugging and reconnecting.

The address is retained only in the page, can be forgotten, and is not
written to history or localStorage. The Read account balances action sends
it to the configured RPC, so use a trusted provider. The SDK may itself
contact Ledger services for device and application context; no transaction
check token is configured. No claim is made that the SDK is fully offline.
Address retrieval is not restricted to a network, but balance queries
verify the chain ID and previously observed block hash, vault asset and
token decimals before requesting account data. Show underlying balance,
managed rUSDC balance, estimated underlying value, maxRedeem, maxWithdraw,
allowance and native gas balance. Values may be unavailable; they are
never represented as fabricated zero. No approval or deposit is possible.

For local Apache testing only, after building copy vendor/ (including the
license notice) alongside assets/, css/, js/, index.html and config.json.
Do not copy ledger/node_modules or the build source into the document root.

## Ledger treasury transactions (0.47.0, local research only)

Restart disposable Anvil and deploy the new managed vault (old 0.44.0
vaults do not implement checked operations). Rebuild the Ledger bundle
with the 0.47.0 lockfile. Serve the dashboard at http://localhost:8080/
or http://127.0.0.1:8080/. The transaction panel rejects public origins,
non-loopback RPCs, chain IDs other than 31337, and Anvil forks. It cannot
protect against deliberately malicious software or a local RPC impersonator.
Use a dedicated research account/path; do not send real assets to Anvil.

After verifying an address on Ledger, fund its disposable local account
using the demo addresses (replace each variable with the printed value):

```sh
bash contracts/script/local-fund-ledger.sh "$LEDGER_ADDRESS" "$TOKEN" "$VAULT"
```

This sets that account's local ETH balance to 1 test ETH and mints 100
additional mock USDC. It does not fund any real network. Connect to the
new Observatory, then select an operation in the local test panel:

1. Approve exact USDC, e.g. 10. Prepare and simulate, review the data,
   sign only if clearly displayed on Ledger, verify and broadcast.
   Check the receipt. An existing nonzero allowance must be revoked
   first unless it already equals the desired deposit.
2. Deposit the same amount, e.g. 10 USDC. Preview output, minimum
   and deadline; prepare, review, sign and broadcast separately.
3. Refresh account balances, then redeem e.g. 1 rUSDC, within the
   actual limit. Review, sign and broadcast the checked redemption.
4. Refresh both treasury and account after a successful receipt.
   A failed or uncertain send must be investigated by transaction hash
   before preparing another operation. Revoke leftover allowance if needed.

All input amounts use exact integer units (USDC 6 decimals, shares 18).
The user selects 0–100 bps slippage, default 50. The minimum output and
ten-minute chain-time deadline are part of the actual checked contract
call. The signer receives a type-2 transaction, chain ID 31337, zero ETH
value, explicit fee maximum and zero priority fee for local Anvil.
The software recovers the signer and compares the entire unsigned
transaction before allowing a separate broadcast action. The RPC
rechecks chain, genesis, deployment, nonce, simulation, allowance and
gas. The receipt is explicitly requested; no signature or raw transaction
is persisted. A signed raw local transaction is still potentially
replayable on a different chain with the same chain ID and matching state.

**Do not enable blind signing.** Ledger may not recognize the custom
checked methods on local chain 31337; the SDK can fall back to blind
signing, and the dashboard cannot independently attest to exactly what
the device screen displays. Reject such a request. No Ledger transaction
checks token has been obtained; public signing support requires reviewed
ERC-7730 metadata, deployment identity, Clear Signing support, hardware
validation and independent security review. A software-only test on
disposable Anvil is provided if clear signing is unavailable:

```sh
# from repository root; use new demo address, with Anvil still running:
OBSERVATORY="$OBSERVATORY" node treasury-observatory/test/local-roundtrip.mjs
```

The test creates a fresh software-only ephemeral account and exercises
approval, checked deposit, checked redeem, receipt and allowance
reconciliation. It never uses the Ledger or real funds. The optional
SDK bundle is still generated locally; keep it off public hosts.

## Apache deployment

Copy only index.html, config.json, assets/, css/ and js/ under a document-root
subdirectory named treasury-observatory (not the whole repository).
The directory can be served at /treasury-observatory/ or a separate host.
Use the normal HTTPS virtual host and ensure Apache serves .mjs as
text/javascript (for example `AddType text/javascript .mjs` in the
virtual host). Serve config.json as application/json. Disable directory
listing. Example from the repository root, replacing the document root:

```sh
DEST=/path/to/apache/document-root/treasury-observatory
mkdir -p "$DEST"
cp treasury-observatory/index.html treasury-observatory/config.json "$DEST/"
cp -R treasury-observatory/assets treasury-observatory/css treasury-observatory/js "$DEST/"
```

The assets/ directory contains exact copies of web/rebalancium.svg and
web/rusdc.svg, including the project favicon. Keep them synchronized with
those original assets. The rUSDC icon identifies the managed vault share
here; the legacy bookkeeping token shares its symbol, so contract address
and chain ID remain the authoritative identifiers.

No Apache modules beyond static file serving are required. On an HTTPS
public site use a compatible HTTPS read RPC or a tightly restricted
same-origin read-only gateway. HTTP mixed content and CORS can block
browser access. Do not publish RPC secrets in config.json, static files,
or JavaScript. Anvil must remain local; the public site default must not
point to a private development service. For a future reviewed Base
deployment set chainId 8453, an HTTPS read-only endpoint and the verified
Observatory address; never infer identity from ticker or deploy test
contracts with real funds. Set connect-src in the CSP to the approved
endpoint(s) for that hosting environment; the prototype permits
user-configured HTTP(S) endpoints. Serve security headers including
frame-ancestors 'none' from Apache. The transaction interface is restricted to local HTTP localhost and non-forked Anvil chain 31337.
Leave the optional Ledger bundle uninstalled on public research hosts until
hardware validation and security review are complete.

Configuration is loaded from config.json; an explicit Connect action
starts polling. Optional labels maps verified lowercase adapter addresses
to human-readable names. RPC endpoint is not persisted in localStorage
because it may include credentials; the expected chain ID, Observatory,
polling cadence, block tag and local recording preference are saved.

## Data and history

- One read-only observation per selected block with chain ID, block
  number, timestamp and hash verified before publication. A second block
  lookup guards against a changed block during eth_call. No signing.
  These checks do not prove that the configured contract or RPC is honest.
- All accounting fields remain decimal strings/BigInt. Display amounts
  are truncated for readability. Unavailable fields are null, not zero.
  Charts and approximate performance ratios use floating point only
  for visual presentation. All raw underlying amounts are six decimals,
  shares 18 decimals and percentages basis points.
- Comparison between actual and target allocation, grouped liquidity,
  lifetime supplied/recalled flows, position cash-flow P/L, and alerts.
  External protocol labels are operator-supplied; identity is address-based.
- History is stored in browser IndexedDB, separated by chain/genesis,
  Observatory, vault, manager, asset and block selection. A repeated block
  replaces its previous observation. A detected replacement of the most
  recent stored block stops recording until history is cleared. Older
  reorgs are not exhaustively audited; latest is provisional, choose
  safe/finalized where supported. Clearing browser data loses history.
  No background collection when the page is closed, no server database,
  no import or automatic backfill. Export JSON (all observed positions)
  or CSV (overview raw numeric values). Recording is optional.
- Select a chart series: share value, aggregate NAV, available liquidity,
  or an individual adapter's cash-flow P/L. The observed share-value
  return compares valid nonzero-supply endpoint quotes, and annualization
  is an illustrative geometric extrapolation only after seven days.
  It is not interest-only, a forecast, guaranteed yield or a personalized
  return. The aggregate NAV changes with cash flows, so not a return.
  No per-protocol APR/APY calculation without a flow-adjusted methodology.
- A failed refresh visibly marks prior values stale; it does not append
  fabricated observations. Partial quotes preserve only valid fields.

## Tests

```sh
node --test treasury-observatory/test/*.test.mjs
# Install the optional ledger dependencies first for transaction codec tests.
```

Node is only needed for development tests. Optional browser smoke test
uses Playwright installed in a development environment (not served or
needed at runtime); install Chromium using the Playwright tooling or
point CHROMIUM to a compatible browser executable:

```sh
node treasury-observatory/test/browser.mjs
```

The smoke fixture models the local demo values and checks browser
presentation, local history deduplication, export and disconnect.
Validate again against the actual Anvil demo after installation.

See [contract Observatory specification](../contracts/observatory/README.md)
and [operations](../contracts/OPERATIONS.md).


The Ledger tests cover the derivation path, observable cancellation, precision,
chain/block and asset checks, unavailable quotes, and read-only RPC allowance.
The actual hardware address verification must be tested on a physical Ledger;
physical signing is not validated and there is no claim of production readiness.
