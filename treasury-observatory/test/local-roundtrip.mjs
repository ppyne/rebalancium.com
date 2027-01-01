// Explicit integration test on disposable local Anvil only; fresh ephemeral software key.
// Does not exercise physical Ledger or public RPCs.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {execFileSync} from 'node:child_process';
import {snapshot} from '../js/rpc.mjs';
import {prepareLocal,broadcastLocal,localReceipt} from '../js/local-trade.mjs';
import {unsignedBytes,attachSignature,verifySigned} from '../ledger/tx-codec.mjs';
import {readAccount} from '../js/ledger-balances.mjs';
const {Wallet,keccak256}=createRequire(new URL('../ledger/package.json',import.meta.url))('ethers');
const cfg={rpcUrl:'http://127.0.0.1:18545',chainId:'31337',observatory:process.env.OBSERVATORY,refreshSeconds:30,blockTag:'latest'};
const origin='http://127.0.0.1:8080';
const wallet=Wallet.createRandom();
let snap=await snapshot(cfg);
execFileSync('bash',['contracts/script/local-fund-ledger.sh',wallet.address,snap.overview.underlying,snap.overview.vaultAddress],{stdio:'inherit'});
for(const [kind,amount] of [['approve','10'],['deposit','10'],['redeem','1']]){
 snap=await snapshot(cfg);
 const p=await prepareLocal(cfg,snap,wallet.address,kind,amount,'50',fetch,origin);
 const raw=attachSignature(p,wallet.signingKey.sign(keccak256(unsignedBytes(p))));
 const hash=await broadcastLocal(cfg,p,raw,verifySigned,fetch,origin);
 const receipt=await localReceipt(cfg,hash,fetch,origin);
 assert.equal(receipt.status,'0x1');
 console.log('PASS',kind,hash);
}
snap=await snapshot(cfg);const account=await readAccount(cfg,snap,wallet.address);
assert.equal(account.allowance,'0');assert(BigInt(account.shares)>0n);assert(BigInt(account.usdc)>90000000n);
console.log('PASS checked deposit/redeem round trip; exact allowance consumed; no physical Ledger used.');
