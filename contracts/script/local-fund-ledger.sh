#!/usr/bin/env bash
# Disposable local Anvil only. Never uses a Ledger key or a public endpoint.
set -euo pipefail
RPC=http://127.0.0.1:18545
[ "$#" = 3 ] || { echo "Usage: $0 LEDGER_ADDRESS MOCK_USDC VAULT" >&2; exit 1; }
ACCOUNT=$1 TOKEN=$2 VAULT=$3
for a in "$ACCOUNT" "$TOKEN" "$VAULT"; do
  [[ "$a" =~ ^0x[0-9a-fA-F]{40}$ ]] || { echo "Invalid address" >&2; exit 1; }
done
[ "$(cast chain-id --rpc-url "$RPC")" = 31337 ]
cast rpc --rpc-url "$RPC" anvil_nodeInfo | python3 -c 'import json,sys; d=json.load(sys.stdin); assert not any(v is not None and v is not False for v in (d.get("forkConfig") or {}).values()), "Non-forked Anvil required"'
[ "$(cast call --rpc-url "$RPC" "$TOKEN" 'symbol()(string)')" = '"mUSDC"' ]
[ "$(cast call --rpc-url "$RPC" "$VAULT" 'checkedOperationsVersion()(uint256)' | awk '{print $1}')" = 1 ]
actual=$(cast call --rpc-url "$RPC" "$VAULT" 'asset()(address)' | tr '[:upper:]' '[:lower:]')
[ "$actual" = "$(printf '%s' "$TOKEN" | tr '[:upper:]' '[:lower:]')" ]
cast rpc --rpc-url "$RPC" anvil_setBalance "$ACCOUNT" 0xde0b6b3a7640000 >/dev/null
cast send --rpc-url "$RPC" --from 0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266 --unlocked "$TOKEN" 'mint(address,uint256)' "$ACCOUNT" 100000000 >/dev/null
echo 'Funded disposable Anvil account with 1 test ETH (balance set) and 100 additional mock USDC.'
