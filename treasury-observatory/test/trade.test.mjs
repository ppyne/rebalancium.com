import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {parseAmount,localConfig} from '../js/local-trade.mjs';
import {unsignedBytes,attachSignature,verifySigned} from '../ledger/tx-codec.mjs';
const {Wallet,keccak256}=createRequire(new URL('../ledger/package.json',import.meta.url))('ethers');
const wallet=Wallet.createRandom(),vault='0x0000000000000000000000000000000000000001',asset='0x0000000000000000000000000000000000000002';
const word=n=>BigInt(n).toString(16).padStart(64,'0');
const plan={kind:'deposit',who:wallet.address,vault,asset,to:vault,amount:'1000000',minimum:'1000000000000000000',deadline:'2000000000',data:'0xf232f264'+word(1000000)+word(10n**18n)+word(2000000000),nonce:0,gasLimit:'200000',gasPrice:'1000000000',chainId:'31337'};
test('exact decimal input and local-only gate',()=>{
  assert.equal(parseAmount('1.000001',6),1000001n);
  assert.throws(()=>parseAmount('0',6));assert.throws(()=>parseAmount('1.0000001',6));assert.throws(()=>parseAmount('1e3',6));
  const c={rpcUrl:'http://127.0.0.1:18545',chainId:'31337'};
  assert.equal(localConfig(c,'http://localhost:8080'),c);
  assert.throws(()=>localConfig(c,'https://rebalancium.com'));assert.throws(()=>localConfig({...c,chainId:'8453'},'http://localhost:8080'));
  assert.throws(()=>localConfig({...c,rpcUrl:'http://127.0.0.1:18545/?x=y'},'http://localhost:8080'));
});
test('unsigned exact plan and recovered signer',()=>{
  const sig=wallet.signingKey.sign(keccak256(unsignedBytes(plan))),raw=attachSignature(plan,sig);
  assert.match(verifySigned(plan,raw),/^0x[0-9a-f]{64}$/);
  assert.throws(()=>verifySigned({...plan,nonce:1},raw));
  assert.throws(()=>verifySigned({...plan,who:Wallet.createRandom().address},raw));
  assert.throws(()=>unsignedBytes({...plan,chainId:'8453'}));
  assert.throws(()=>unsignedBytes({...plan,data:plan.data.slice(0,-1)+'1'}));
});
