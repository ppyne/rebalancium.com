# Treasury Observatory Dashboard 0.45.0

A standalone, static, read-only browser application for the 0.44.0
TreasuryObservatory. No runtime npm package, framework, PHP, database server,
wallet, signing or transaction methods. It does not deploy contracts.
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
frame-ancestors 'none' from Apache. No wallet or transaction interface
is enabled in this release.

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
node --test treasury-observatory/test/observatory.test.mjs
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
