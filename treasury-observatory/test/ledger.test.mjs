import test from 'node:test';
import assert from 'node:assert/strict';
import {validateDerivationPath,verifiedAddress,waitObservable} from '../js/ledger-core.mjs';
import {readAccount} from '../js/ledger-balances.mjs';
import {decodeObserve} from '../js/abi.mjs';
import {addr,hash,fixture,cfg,block} from './fixture.mjs';
const account=addr(99);
const s={...decodeObserve(fixture()),observatory:cfg.observatory,blockHash:block.hash,genesisHash:hash(0)};
const hex=n=>'0x'+BigInt(n).toString(16).padStart(64,'0');
function mock({badAsset=false,badChain=false,reorg=false,badQuote=false}={}){
  const calls=[];let checks=0;
  return {calls,fetcher:async(url,init)=>{
    const q=JSON.parse(init.body);calls.push(q);let result;
    if(q.method==='eth_chainId')result=badChain?'0x1':'0x7a69';
    else if(q.method==='eth_getBlockByNumber')result={...block,hash:reorg&&++checks>1?hash(999):block.hash};
    else if(q.method==='eth_getBalance')result='0x1234';
    else if(q.method==='eth_call'){
      assert.equal(q.params[1],'0x16');const {to,data}=q.params[0],sel=data.slice(0,10);
      if(sel==='0x38d52e0f')result=hex(BigInt(badAsset?addr(100):s.overview.underlying));
      else if(sel==='0x313ce567')result=hex(to===s.overview.underlying?6:18);
      else if(sel==='0x70a08231'){assert(data.endsWith(account.slice(2)));result=hex(to===s.overview.underlying?1000000n:2n*10n**18n);}
      else if(sel==='0xdd62ed3e')result=hex(0);
      else if(sel==='0xd905777e')result=hex(10n**18n);
      else if(sel==='0xce96cb77')result=badQuote?'0x':hex(1000000);
      else if(sel==='0x07a2d13a')result=hex(2099998);
      else throw Error('Unexpected selector '+sel);
    }else throw Error('Unexpected RPC method '+q.method);
    return {ok:true,json:async()=>({jsonrpc:'2.0',id:q.id,result})};
  }};
}
test('Accept standard Ethereum derivation paths and reject unsupported path',()=>{
  assert.equal(validateDerivationPath("m/44'/60'/2'/0/0"),"m/44'/60'/2'/0/0");
  assert.throws(()=>validateDerivationPath("m/44'/1'/0'/0/0"));
  assert.throws(()=>validateDerivationPath("m/44'/60'/2147483648'/0/0"));
  assert.throws(()=>verifiedAddress('0x...'));assert.throws(()=>verifiedAddress(addr(0)));
  assert.equal(verifiedAddress(account),account);
});
test('Observable synchronous completion and cleanup',async()=>{
  let disposed=0;
  const obs={subscribe(o){o.next('ready');o.complete();return {unsubscribe(){disposed++;}};}};
  assert.equal(await waitObservable(obs,v=>({done:true,value:v})),'ready');
  assert.equal(disposed,1);
});
test('Observable cancellation rejects and unsubscribes',async()=>{
  const abort=new AbortController();let disposed=0;
  const obs={subscribe(){return {unsubscribe(){disposed++;}};}};
  const p=waitObservable(obs,()=>({done:false}),abort.signal);abort.abort();await assert.rejects(p,/canceled/);assert.equal(disposed,1);
});
test('Read exact balances with verified asset and block; no write RPC',async()=>{
  const m=mock(),r=await readAccount(cfg,s,account,m.fetcher);
  assert.equal(r.usdc,'1000000');assert.equal(r.shares,'2000000000000000000');assert.equal(r.value,'2099998');assert.equal(r.maxWithdraw,'1000000');assert.equal(r.allowance,'0');assert.equal(r.native,'4660');assert.equal(r.blockHash,s.blockHash);
  assert(m.calls.every(x=>['eth_chainId','eth_getBlockByNumber','eth_call','eth_getBalance'].includes(x.method)));
});
test('Reject incorrect chain or asset before sending account calls',async()=>{
  for(const settings of [{badAsset:true},{badChain:true}]){const m=mock(settings);await assert.rejects(readAccount(cfg,s,account,m.fetcher));assert(!m.calls.some(x=>JSON.stringify(x.params).includes(account.slice(2))));}
});
test('Do not report failed quote as zero; reject changed block',async()=>{
  const m=mock({badQuote:true});const r=await readAccount(cfg,s,account,m.fetcher);assert.equal(r.maxWithdraw,null);
  await assert.rejects(readAccount(cfg,s,account,mock({reorg:true}).fetcher),/changed/);
});
