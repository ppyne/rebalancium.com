import {prepareLocal,broadcastLocal,localReceipt,localConfig} from './local-trade.mjs';
import {formatUnits} from './analytics.mjs';
const $=id=>document.getElementById(id);
let state={},plan=null,signed=null,hash=null,busy=false,controller=null,revision=0;
const identity=s=>s.context&&s.account?[s.context.config.rpcUrl,s.context.s.genesisHash,s.context.s.observatory,s.context.s.overview.vaultAddress,s.account,s.path].join(':'):'';
export const tradeBusy=()=>busy;
function status(s){$('trade-status').textContent=s;}
function allowed(){try{localConfig(state.context?.config);return !!state.account&&!!state.sdk?.signLocalLedger&&!!state.path;}catch{return false;}}
function controls(){
  const enabled=allowed()&&!busy;
  $('trade-prepare').disabled=!enabled;
  $('trade-sign').disabled=!enabled||!plan||!!signed;
  $('trade-submit').disabled=!enabled||!signed||!$('trade-reviewed').checked;
  $('trade-reviewed').disabled=!signed||busy;
  $('trade-receipt').disabled=!enabled||!hash;
  $('trade-cancel').disabled=!controller;
  for(const id of ['trade-kind','trade-amount','trade-slippage'])$(id).disabled=busy;
  if(!allowed()&&!busy)status('Connect the verified Ledger account and local non-forked Anvil deployment first.');
}
function discard(){plan=null;signed=null;$('trade-reviewed').checked=false;$('trade-plan').textContent='No transaction prepared.';controls();}
export function updateTradeState(next){
  const prior=identity(state);state=next;
  if(prior!==identity(next)){
    revision++;controller?.abort();discard();hash=null;
  }
  controls();
}
function review(p){
  const deposit=p.kind==='deposit',redeem=p.kind==='redeem';
  const lines=['Operation: '+p.kind,'Chain ID: '+p.chainId,'Account: '+p.who,'Verified HD path: '+state.path,'Destination: '+p.to,'Vault: '+p.vault,'Input: '+formatUnits(p.amount,redeem?18:6,redeem?18:6)+(redeem?' rUSDC':' USDC')];
  if(p.quote!==null)lines.push('Quoted output: '+formatUnits(p.quote,deposit?18:6,deposit?18:6)+(deposit?' rUSDC':' USDC'),'Minimum output: '+formatUnits(p.minimum,deposit?18:6,deposit?18:6)+(deposit?' rUSDC':' USDC'),'Deadline (chain time): '+new Date(Number(p.deadline)*1000).toISOString());
  lines.push('Nonce: '+p.nonce,'Gas limit: '+p.gasLimit,'Maximum gas cost: '+formatUnits(BigInt(p.gasLimit)*BigInt(p.gasPrice),18,18)+' test ETH','Calldata: '+p.data);
  $('trade-plan').textContent=lines.join('\n');
}
export function initTradePanel(){
  controls();
  for(const id of ['trade-kind','trade-amount','trade-slippage'])$(id).addEventListener('change',()=>{if(!busy)discard();});
  $('trade-reviewed').addEventListener('change',controls);
  $('trade-prepare').addEventListener('click',async()=>{
    if(!allowed()||busy)return;discard();busy=true;controls();const t=revision,ctx=state.context,who=state.account;
    status('Validating local deployment, allowance, amount, limits and simulation…');
    try{const p=await prepareLocal(ctx.config,ctx.s,who,$('trade-kind').value,$('trade-amount').value.trim(),$('trade-slippage').value);if(t!==revision)return;plan=p;review(p);status('Prepared. Review all amounts and destination before requesting a Ledger signature.');}
    catch(e){if(t===revision)status('Preparation failed: '+e.message);}
    finally{busy=false;controls();}
  });
  $('trade-sign').addEventListener('click',async()=>{
    if(!allowed()||busy||!plan||signed)return;
    const p=plan,t=revision,path=state.path,sdk=state.sdk;busy=true;controller=new AbortController();controls();
    const active=controller,timeout=setTimeout(()=>active.abort(),180000);
    try{
      // The WebHID picker is invoked within this explicit click.
      const raw=await sdk.signLocalLedger(path,p,{signal:active.signal,onStatus:status});
      if(t!==revision||active.signal.aborted)return;
      hash=sdk.verifySigned(p,raw);signed=raw;$('trade-reviewed').checked=false;
      status('Signature recovered and matches the prepared account and transaction. Nothing broadcast. Review device confirmation before submitting.');
    }catch(e){if(t===revision)status('Signing stopped: '+e.message);}
    finally{clearTimeout(timeout);controller=null;busy=false;controls();}
  });
  $('trade-cancel').addEventListener('click',()=>{controller?.abort();status('Canceling. Close the device picker if still open.');});
  $('trade-submit').addEventListener('click',async()=>{
    if(!allowed()||busy||!plan||!signed||!$('trade-reviewed').checked)return;
    const p=plan,raw=signed,ctx=state.context,sdk=state.sdk,t=revision;
    busy=true;signed=null;controls();status('Revalidating nonce, current chain, gas and simulation before local broadcast…');
    try{const tx=await broadcastLocal(ctx.config,p,raw,sdk.verifySigned);if(t!==revision)return;hash=tx;status('Broadcast to local Anvil: '+tx+' — check receipt.');}
    catch(e){if(t===revision)status('Submission failed or uncertain: '+e.message+' — inspect receipt/hash before retrying: '+hash);}
    finally{discard();busy=false;controls();}
  });
  $('trade-receipt').addEventListener('click',async()=>{
    if(!allowed()||busy||!hash)return;busy=true;controls();const t=revision;
    try{const r=await localReceipt(state.context.config,hash);if(t!==revision)return;status(!r?'No receipt yet: '+hash:r.status==='0x1'?'Confirmed successfully in block '+BigInt(r.blockNumber)+' — refresh treasury and account balances.':'Transaction reverted: '+hash);}
    catch(e){if(t===revision)status('Receipt unavailable: '+e.message);}
    finally{busy=false;controls();}
  });
  window.addEventListener('pagehide',()=>{controller?.abort();signed=null;plan=null;});
}
