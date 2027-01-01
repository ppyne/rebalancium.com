// Explicitly local Anvil R&D only. Public observation uses a separate RPC client.
import {snapshot,hashPattern} from './rpc.mjs';
import {verifiedAddress} from './ledger-core.mjs';
const methods=new Set(['eth_chainId','eth_getBlockByNumber','anvil_nodeInfo','eth_getTransactionCount','eth_gasPrice','eth_getBalance','eth_call','eth_estimateGas','eth_sendRawTransaction','eth_getTransactionReceipt']);
export const LOCAL_RPC='http://127.0.0.1:18545/';
const UINT=(1n<<256n)-1n;
const word=n=>{n=BigInt(n);if(n<0n||n>UINT)throw Error('Value outside uint256');return n.toString(16).padStart(64,'0');};
const aw=a=>verifiedAddress(a).slice(2).padStart(64,'0');
const q=n=>'0x'+BigInt(n).toString(16);
const uint=r=>{if(typeof r!=='string'||!/^0x[0-9a-f]{64}$/i.test(r))throw Error('Invalid ABI reply');return BigInt(r);};
const quantity=r=>{if(typeof r!=='string'||!/^0x(?:0|[1-9a-f][0-9a-f]*)$/i.test(r))throw Error('Invalid RPC quantity');return BigInt(r);};
export function parseAmount(input,decimals){
  if(typeof input!=='string'||!/^\d+(?:\.\d+)?$/.test(input)||input.length>100)throw Error('Enter a positive decimal amount.');
  const [whole,fraction='']=input.split('.');if(fraction.length>decimals)throw Error('Too many decimal places.');
  const n=BigInt(whole)*10n**BigInt(decimals)+BigInt(fraction.padEnd(decimals,'0')||'0');
  if(n<=0n||n>UINT)throw Error('Amount outside allowed range.');return n;
}
export function localConfig(c,origin=globalThis.location?.origin){
  if(!c||new URL(c.rpcUrl,origin).href!==LOCAL_RPC||String(c.chainId)!=='31337'||!/^http:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?$/.test(origin||''))throw Error('Transactions are restricted to local HTTP localhost and Anvil 127.0.0.1:18545, chain 31337.');
  return c;
}
let id=0;
async function localRPC(c,method,params=[],fetcher=fetch){
  if(!methods.has(method))throw Error('Unsupported local RPC method');
  const req=++id;
  const r=await fetcher(LOCAL_RPC,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:req,method,params}),credentials:'omit',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(15000)});
  if(!r.ok)throw Error('Local RPC HTTP '+r.status);
  const x=await r.json();if(x.id!==req||x.jsonrpc!=='2.0'||x.error||!Object.hasOwn(x,'result'))throw Error(x.error?.message||'Invalid local RPC response');return x.result;
}
async function identify(c,fetcher,origin){
  localConfig(c,origin);const call=(m,p)=>localRPC(c,m,p,fetcher);
  const [info,chain]=await Promise.all([call('anvil_nodeInfo',[]),call('eth_chainId',[])]);
  if(!info||typeof info!=='object'||quantity(chain)!==31337n||String(info.environment?.chainId)!=='31337'||!info.forkConfig||Object.values(info.forkConfig).some(x=>x!==null&&x!==false&&x!==undefined))throw Error('Expected disposable non-forked Anvil chain 31337.');
  return call;
}
export async function prepareLocal(c,observed,account,kind,input,slippageBps='50',fetcher=fetch,origin=globalThis.location?.origin){
  const call=await identify(c,fetcher,origin),who=verifiedAddress(account);
  if(!['approve','revoke','deposit','redeem'].includes(kind))throw Error('Unknown operation');
  const fresh=await snapshot({...c,blockTag:'latest'},fetcher),o=fresh.overview;
  if(fresh.genesisHash!==observed.genesisHash||fresh.observatory!==observed.observatory||o.vaultAddress!==observed.overview.vaultAddress||o.underlying!==observed.overview.underlying||o.managerAddress!==observed.overview.managerAddress)throw Error('Deployment changed; reconnect.');
  if(o.vaultNAV===null||o.oneShareValue===null||o.availableLiquidity===null)throw Error('Treasury quotes unavailable.');
  const vault=verifiedAddress(o.vaultAddress),asset=verifiedAddress(o.underlying),at=q(o.blockNumber);
  const view=(to,data)=>call('eth_call',[{from:who,to,data},at]);
  if(uint(await view(vault,'0x2b3a75f1'))!==1n)throw Error('Redeploy the 0.47.0 checked vault.');
  if(uint(await view(vault,'0x38d52e0f'))!==BigInt(asset)||uint(await view(asset,'0x313ce567'))!==6n||uint(await view(vault,'0x313ce567'))!==18n)throw Error('Asset/decimals mismatch.');
  const amount=kind==='revoke'?0n:parseAmount(input,kind==='redeem'?18:6);
  const allowance=uint(await view(asset,'0xdd62ed3e'+aw(who)+aw(vault)));
  let to,data,quote=null,minimum=null,deadline=null;
  if(kind==='approve'||kind==='revoke'){
    if(kind==='approve'&&amount>uint(await view(asset,'0x70a08231'+aw(who))))throw Error('Approval exceeds local mock USDC balance.');
    if(kind==='approve'&&allowance!==0n)throw Error('Existing allowance is nonzero; revoke it first or use the exact existing allowance.');
    if(kind==='revoke'&&allowance===0n)throw Error('No allowance to revoke.');
    to=asset;data='0x095ea7b3'+aw(vault)+word(amount);
  }else{
    if(!/^\d{1,3}$/.test(slippageBps)||BigInt(slippageBps)>100n)throw Error('Slippage tolerance must be 0–100 bps.');
    const deposit=kind==='deposit';
    const balance=uint(await view(deposit?asset:vault,'0x70a08231'+aw(who)));
    const limit=uint(await view(vault,(deposit?'0x402d267d':'0xd905777e')+aw(who)));
    if(amount>balance||amount>limit)throw Error('Amount exceeds wallet balance or vault limit.');
    if(deposit&&allowance!==amount)throw Error('Approve exactly this amount before depositing (revoke a different allowance first).');
    quote=uint(await view(vault,(deposit?'0xef8b30f7':'0x4cdad506')+word(amount)));
    minimum=quote*(10000n-BigInt(slippageBps))/10000n;if(minimum<=0n)throw Error('Minimum output would be zero.');
    deadline=BigInt(o.timestamp)+600n;to=vault;
    data=(deposit?'0xf232f264':'0xb6c37bb2')+word(amount)+word(minimum)+word(deadline);
  }
  const request={from:who,to,data,value:'0x0'};
  const simulated=await view(to,data);
  if((kind==='approve'||kind==='revoke')&&uint(simulated)!==1n)throw Error('Approval simulation did not return true.');
  if(minimum!==null&&uint(simulated)<minimum)throw Error('Checked operation simulation failed.');
  const [nonce,price,estimated,native]=await Promise.all([call('eth_getTransactionCount',[who,'pending']),call('eth_gasPrice',[]),call('eth_estimateGas',[request]),call('eth_getBalance',[who,'pending'])]);
  const gas=(quantity(estimated)*120n+99n)/100n,gasPrice=quantity(price),n=quantity(nonce);
  if(gas<=0n||gas>10000000n||gasPrice<=0n||gas*gasPrice>quantity(native)||n>BigInt(Number.MAX_SAFE_INTEGER))throw Error('Gas/nonce check failed; fund test account with local mock ETH.');
  const after=await call('eth_getBlockByNumber',[at,false]);
  if(after?.hash?.toLowerCase()!==fresh.blockHash)throw Error('Selected block changed.');
  return {kind,who,vault,asset,to,data,amount:amount.toString(),quote:quote?.toString()??null,minimum:minimum?.toString()??null,deadline:deadline?.toString()??null,nonce:Number(n),gasLimit:gas.toString(),gasPrice:gasPrice.toString(),chainId:'31337',genesisHash:fresh.genesisHash,blockHash:fresh.blockHash,blockNumber:o.blockNumber,observatory:fresh.observatory};
}
export async function revalidateLocal(c,plan,fetcher=fetch,origin=globalThis.location?.origin){
  const call=await identify(c,fetcher,origin),fresh=await snapshot({...c,blockTag:'latest'},fetcher);
  const o=fresh.overview;
  if(fresh.genesisHash!==plan.genesisHash||fresh.observatory!==plan.observatory||o.vaultAddress!==plan.vault||o.underlying!==plan.asset||o.vaultNAV===null||o.availableLiquidity===null)throw Error('Deployment or quotes changed.');
  if(plan.deadline!==null&&BigInt(o.timestamp)>BigInt(plan.deadline))throw Error('Transaction expired; prepare again.');
  if(quantity(await call('eth_getTransactionCount',[plan.who,'pending']))!==BigInt(plan.nonce))throw Error('Account nonce changed; prepare again.');
  const at=q(o.blockNumber),tx={from:plan.who,to:plan.to,data:plan.data,value:'0x0'};
  const simulated=uint(await call('eth_call',[tx,at]));
  if(plan.minimum!==null&&simulated<BigInt(plan.minimum)||plan.minimum===null&&simulated!==1n)throw Error('Transaction simulation no longer matches.');
  if(plan.kind==='deposit'||plan.kind==='approve'||plan.kind==='revoke'){
    const a=uint(await call('eth_call',[{to:plan.asset,data:'0xdd62ed3e'+aw(plan.who)+aw(plan.vault)},at]));
    if(plan.kind==='deposit'&&a!==BigInt(plan.amount)||plan.kind==='approve'&&a!==0n||plan.kind==='revoke'&&a===0n)throw Error('Allowance changed; prepare again.');
  }
  const gas=quantity(await call('eth_estimateGas',[tx]));
  if(gas>BigInt(plan.gasLimit)||quantity(await call('eth_getBalance',[plan.who,'pending']))<BigInt(plan.gasLimit)*BigInt(plan.gasPrice))throw Error('Gas estimate or balance changed; prepare again.');
  const after=await call('eth_getBlockByNumber',[at,false]);if(after?.hash?.toLowerCase()!==fresh.blockHash)throw Error('Selected block changed.');
  return call;
}
export async function broadcastLocal(c,plan,signed,verify,fetcher=fetch,origin=globalThis.location?.origin){
  const expected=verify(plan,signed);if(!hashPattern.test(expected))throw Error('Signature verification failed.');
  const call=await revalidateLocal(c,plan,fetcher,origin);
  const hash=await call('eth_sendRawTransaction',[signed]);
  if(hash?.toLowerCase()!==expected.toLowerCase())throw Error('Unexpected transaction hash; inspect chain before retrying.');
  return hash;
}
export async function localReceipt(c,hash,fetcher=fetch,origin=globalThis.location?.origin){
  if(!hashPattern.test(hash))throw Error('Invalid transaction hash');
  const call=await identify(c,fetcher,origin);return call('eth_getTransactionReceipt',[hash]);
}
