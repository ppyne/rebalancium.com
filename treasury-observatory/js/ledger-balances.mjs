import {rpc,addressPattern,hashPattern} from './rpc.mjs';
import {verifiedAddress} from './ledger-core.mjs';
const SELECTORS={asset:'38d52e0f',decimals:'313ce567',balance:'70a08231',allowance:'dd62ed3e',maxRedeem:'d905777e',maxWithdraw:'ce96cb77',convert:'07a2d13a'};
const word=a=>verifiedAddress(a).slice(2).padStart(64,'0');
const uintWord=n=>BigInt(n).toString(16).padStart(64,'0');
function uint(raw){if(typeof raw!=='string'||!/^0x[0-9a-f]{64}$/i.test(raw))throw Error('Invalid ABI uint256 response.');return BigInt(raw);}
function address(raw){if(typeof raw!=='string'||!/^0x0{24}[0-9a-f]{40}$/i.test(raw))throw Error('Invalid ABI address response.');return verifiedAddress('0x'+raw.slice(-40));}
export async function readAccount(config,s,account,fetcher=fetch){
  const who=verifiedAddress(account),o=s.overview,vault=verifiedAddress(o.vaultAddress),asset=verifiedAddress(o.underlying);
  if(!config||String(config.chainId)!==o.chainId||config.observatory.toLowerCase()!==s.observatory||!hashPattern.test(s.blockHash)||!/^\d+$/.test(o.blockNumber))throw Error('Account observation does not match the selected deployment.');
  const at='0x'+BigInt(o.blockNumber).toString(16),call=(m,p)=>rpc(config.rpcUrl,m,p,fetcher);
  const read=(to,selector,...args)=>call('eth_call',[{to,data:'0x'+selector+args.join('')},at]);
  const check=async()=>{
    const [chain,b]=await Promise.all([call('eth_chainId',[]),call('eth_getBlockByNumber',[at,false])]);
    if(typeof chain!=='string'||!/^0x[0-9a-f]+$/i.test(chain)||BigInt(chain).toString()!==o.chainId||!b||b.hash?.toLowerCase()!==s.blockHash||BigInt(b.number)!==BigInt(o.blockNumber))throw Error('Account block or network changed; refresh the treasury.');
  };
  await check();
  // Verify exact configured asset and expected decimal conventions before
  // sending the account address to the RPC via balance calls.
  const [reported,ad,vd]=await Promise.all([read(vault,SELECTORS.asset),read(asset,SELECTORS.decimals),read(vault,SELECTORS.decimals)]);
  if(address(reported)!==asset||uint(ad)!==6n||uint(vd)!==18n)throw Error('Unexpected vault asset or decimals.');
  const fields=[
    ['usdc',asset,SELECTORS.balance,word(who)],
    ['shares',vault,SELECTORS.balance,word(who)],
    ['allowance',asset,SELECTORS.allowance,word(who),word(vault)],
    ['maxRedeem',vault,SELECTORS.maxRedeem,word(who)],
    ['maxWithdraw',vault,SELECTORS.maxWithdraw,word(who)]
  ];
  const entries=await Promise.all(fields.map(async([key,to,selector,...args])=>{
    try{return [key,uint(await read(to,selector,...args)).toString()];}catch{return [key,null];}
  }));
  const r=Object.fromEntries(entries);
  let value=null;
  if(r.shares!==null&&o.vaultNAV!==null&&o.oneShareValue!==null){try{value=uint(await read(vault,SELECTORS.convert,uintWord(r.shares))).toString();}catch{}}
  let native=null;
  try{const x=await call('eth_getBalance',[who,at]);if(typeof x==='string'&&/^0x[0-9a-f]+$/i.test(x))native=BigInt(x).toString();}catch{}
  await check();
  return {...r,value,native,account:who,chainId:o.chainId,blockNumber:o.blockNumber,blockHash:s.blockHash};
}
