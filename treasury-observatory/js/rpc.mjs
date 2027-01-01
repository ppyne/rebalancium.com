import {decodeObserve,SELECTOR} from './abi.mjs';
export const addressPattern=/^0x[0-9a-f]{40}$/i, hashPattern=/^0x[0-9a-f]{64}$/i;
export function validateConfig(c){
  const u=new URL(c.rpcUrl,typeof location==='undefined'?'http://localhost/':location.href);
  if(!['http:','https:'].includes(u.protocol)||u.username||u.password||u.hash)throw Error('Use an HTTP(S) RPC URL without credentials or fragment');
  if(!addressPattern.test(c.observatory)||/^0x0{40}$/i.test(c.observatory))throw Error('Enter the deployed Observatory address');
  if(!/^\d+$/.test(String(c.chainId))||BigInt(c.chainId)<=0n)throw Error('Invalid expected chain ID');
  if(!Number.isInteger(Number(c.refreshSeconds))||Number(c.refreshSeconds)<5||Number(c.refreshSeconds)>3600)throw Error('Refresh must be 5–3600 seconds');
  if(!['latest','safe','finalized'].includes(c.blockTag))throw Error('Invalid block tag');
  return {...c,rpcUrl:u.href,chainId:BigInt(c.chainId).toString(),observatory:c.observatory.toLowerCase(),refreshSeconds:Number(c.refreshSeconds)};
}
let id=0;
export async function rpc(url,method,params=[],fetcher=fetch){
  if(!['eth_chainId','eth_getBlockByNumber','eth_getCode','eth_call','eth_getBalance'].includes(method))throw Error('Read-only RPC method required');
  const requestId=++id;
  const response=await fetcher(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:requestId,method,params}),cache:'no-store',credentials:'omit',redirect:'error',signal:AbortSignal.timeout(15000)});
  if(!response.ok)throw Error('RPC HTTP '+response.status);
  const data=await response.json();
  if(data.id!==requestId||data.jsonrpc!=='2.0'||data.error||!Object.hasOwn(data,'result'))throw Error(data.error?.message||'Invalid RPC response');
  return data.result;
}
const quantity=/^0x(?:0|[1-9a-f][0-9a-f]*)$/i;
function blockData(b){if(!b||!hashPattern.test(b.hash)||!quantity.test(b.number)||!quantity.test(b.timestamp))throw Error('Invalid block response');return b;}
export async function snapshot(config,fetcher=fetch){
  const c=validateConfig(config), call=(m,p)=>rpc(c.rpcUrl,m,p,fetcher);
  const chain=await call('eth_chainId',[]);
  if(!quantity.test(chain)||BigInt(chain).toString()!==c.chainId)throw Error('RPC chain ID differs from expected network');
  const genesis=blockData(await call('eth_getBlockByNumber',['0x0',false]));
  const block=blockData(await call('eth_getBlockByNumber',[c.blockTag,false]));
  const code=await call('eth_getCode',[c.observatory,block.number]);
  if(typeof code!=='string'||!/^0x(?:[0-9a-f]{2})+$/i.test(code))throw Error('No Observatory code at selected block');
  const result=decodeObserve(await call('eth_call',[{to:c.observatory,data:SELECTOR},block.number]));
  const after=blockData(await call('eth_getBlockByNumber',[block.number,false]));
  const chainAfter=await call('eth_chainId',[]);
  if(chainAfter!==chain||after.hash.toLowerCase()!==block.hash.toLowerCase()||result.overview.blockNumber!==BigInt(block.number).toString()||result.overview.chainId!==c.chainId||result.overview.timestamp!==BigInt(block.timestamp).toString())throw Error('Block or network changed during observation; retry');
  return {...result,observatory:c.observatory,genesisHash:genesis.hash.toLowerCase(),blockHash:block.hash.toLowerCase(),blockTag:c.blockTag,observedAt:new Date().toISOString()};
}
export const collectionKey=s=>[s.overview.chainId,s.genesisHash,s.observatory,s.overview.vaultAddress,s.overview.managerAddress,s.overview.underlying,s.blockTag].join(':');

