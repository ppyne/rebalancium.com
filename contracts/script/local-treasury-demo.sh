#!/usr/bin/env bash
# Local research only. Never uses private keys or a public RPC.
set -euo pipefail
cd "$(dirname "$0")/../.."
RPC=http://127.0.0.1:18545
ACCOUNT=0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266
[ "$(cast chain-id --rpc-url "$RPC")" = 31337 ] || { echo "Expected local chain 31337" >&2; exit 1; }
cast rpc --rpc-url "$RPC" anvil_nodeInfo >/dev/null
forge build --root contracts --offline --skip test >/dev/null
deploy() {
    local contract=$1
    shift
    forge create --root contracts --offline --rpc-url "$RPC" --from "$ACCOUNT" \
        --unlocked --broadcast --json "$contract" "$@" |
        python3 -c 'import json,sys; print(json.load(sys.stdin)["deployedTo"])'
}
send() {
    cast send --rpc-url "$RPC" --from "$ACCOUNT" --unlocked "$@" >/dev/null
}
read_uint() {
    cast call --rpc-url "$RPC" "$@" | awk 'NR==1 {print $1}'
}
assert_eq() {
    [ "$1" = "$2" ] || { echo "Expected $2; got $1" >&2; exit 1; }
}
TOKEN=$(deploy mocks/MockUSDC.sol:MockUSDC --constructor-args 6)
LEGACY=$(deploy RUSDC.sol:RUSDC --constructor-args "$ACCOUNT")
BASELINE=$(deploy RUSDCVault.sol:RUSDCVault --constructor-args "$TOKEN")
VAULT=$(deploy ManagedRUSDCVault.sol:ManagedRUSDCVault --constructor-args "$TOKEN" "$ACCOUNT")
MANAGER=$(deploy treasury/TreasuryManager.sol:TreasuryManager --constructor-args "$TOKEN" "$VAULT")
A=$(deploy mocks/MockYieldAdapter.sol:MockYieldAdapter --constructor-args "$TOKEN" "$MANAGER")
B=$(deploy mocks/MockYieldAdapter.sol:MockYieldAdapter --constructor-args "$TOKEN" "$MANAGER")
C=$(deploy mocks/MockYieldAdapter.sol:MockYieldAdapter --constructor-args "$TOKEN" "$MANAGER")
printf 'ACCOUNT=%s\nTOKEN=%s\nLEGACY=%s\nBASELINE=%s\nVAULT=%s\nMANAGER=%s\nA=%s\nB=%s\nC=%s\n' \
    "$ACCOUNT" "$TOKEN" "$LEGACY" "$BASELINE" "$VAULT" "$MANAGER" "$A" "$B" "$C"
send "$LEGACY" 'mint(uint256)' 1000000
send "$LEGACY" 'burn(uint256)' 1000000
send "$VAULT" 'bindTreasury(address)' "$MANAGER"
OBSERVATORY=$(deploy observatory/TreasuryObservatory.sol:TreasuryObservatory --constructor-args "$VAULT")
printf 'OBSERVATORY=%s\n' "$OBSERVATORY"
send "$VAULT" 'configureTreasury((address,uint16,uint256)[],uint16)' \
    "[($A,4000,1000000000),($B,3000,1000000000),($C,2000,1000000000)]" 1000
send "$TOKEN" 'mint(address,uint256)' "$ACCOUNT" 1000000000
send "$TOKEN" 'approve(address,uint256)' "$VAULT" 1000000000
send "$VAULT" 'deposit(uint256,address)' 1000000000 "$ACCOUNT"
send "$VAULT" 'fundTreasury(uint256)' 1000000000
send "$VAULT" 'rebalanceTreasury()'
assert_eq "$(read_uint "$VAULT" 'totalAssets()(uint256)')" 1000000000
assert_eq "$(read_uint "$VAULT" 'balanceOf(address)(uint256)' "$ACCOUNT")" 1000000000000000000000
assert_eq "$(read_uint "$TOKEN" 'balanceOf(address)(uint256)' "$A")" 400000000
assert_eq "$(read_uint "$TOKEN" 'balanceOf(address)(uint256)' "$B")" 300000000
assert_eq "$(read_uint "$TOKEN" 'balanceOf(address)(uint256)' "$C")" 200000000
send "$TOKEN" 'mint(address,uint256)' "$A" 80000000
send "$TOKEN" 'burn(address,uint256)' "$B" 30000000
assert_eq "$(read_uint "$VAULT" 'totalAssets()(uint256)')" 1050000000
assert_eq "$(read_uint "$VAULT" 'convertToAssets(uint256)(uint256)' 1000000000000000000)" 1049999
echo 'NAV 1050 mock USDC; 1000 shares unchanged (one share quotes 1.049999 USDC).'
send "$A" 'setLockedAssets(uint256)' 480000000
assert_eq "$(read_uint "$VAULT" 'availableLiquidity()(uint256)')" 570000000
send "$VAULT" 'withdraw(uint256,address,address)' 150000000 "$ACCOUNT" "$ACCOUNT"
assert_eq "$(read_uint "$VAULT" 'totalAssets()(uint256)')" 900000000
assert_eq "$(read_uint "$TOKEN" 'balanceOf(address)(uint256)' "$ACCOUNT")" 150000000
echo 'PASS: 150 mock USDC withdrawn; NAV 900 mock USDC. Local chain remains running.'
python3 contracts/script/treasury-observe.py --rpc-url "$RPC" --observatory "$OBSERVATORY"
