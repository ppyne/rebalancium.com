import {validateDerivationPath} from './ledger-core.mjs';
import {readAccount} from './ledger-balances.mjs';
import {formatUnits} from './analytics.mjs';
import {initTradePanel,updateTradeState,tradeBusy} from './trade-panel.mjs';
const $=id=>document.getElementById(id);
let sdk,account=null,accountPath=null,context=null,controller=null,reading=false,generation=0;
function message(s,kind=''){const e=$('ledger-status');e.textContent=s;e.className='ledger-status '+kind;}
function controls(){
  $('ledger-connect').disabled=!sdk||!!controller;
  $('ledger-cancel').disabled=!controller;
  $('ledger-forget').disabled=!account;
  $('ledger-balances').disabled=!account||!context||reading||!!controller;
  $('ledger-path').disabled=!!controller;
  updateTradeState({sdk,account,context,path:accountPath});
}
function clearBalances(){
  for(const id of ['ledger-usdc','ledger-rusdc','ledger-value','ledger-redeem','ledger-withdraw','ledger-allowance','ledger-native'])$(id).textContent='—';
  $('ledger-block').textContent='No account balance observation.';
}
function forget(){generation++;account=null;accountPath=null;reading=false;$('ledger-address').textContent='No address verified';clearBalances();controls();}
export function setLedgerContext(config,s){
  const old=context;
  context=config&&s?{config,s}:null;
  // Do not move an account's displayed balances across an RPC or deployment.
  if(!context||!old||old.config.rpcUrl!==config.rpcUrl||old.s.observatory!==s.observatory||old.s.genesisHash!==s.genesisHash||old.s.overview.chainId!==s.overview.chainId){
    generation++;reading=false;clearBalances();
  }else if(old.s.blockHash!==s.blockHash&&$('ledger-block').textContent.startsWith('Block ')){
    $('ledger-block').textContent+=' · Previous block; refresh account balances.';
  }
  controls();
}
async function loadSDK(){
  if(!globalThis.isSecureContext||!navigator.hid){message('Direct USB connection requires HTTPS or localhost and a WebHID-enabled browser.','warn');return;}
  try{sdk=await import('../vendor/ledger-readonly.mjs');message('Ready for Ledger USB address verification.');}
  catch{message('Optional Ledger bundle not installed. See the installation guide. Public treasury monitoring remains available.','warn');}
  controls();
}
export function initLedgerPanel(){
  initTradePanel();clearBalances();controls();void loadSDK();
  $('ledger-connect').addEventListener('click',async()=>{
    if(!sdk||controller||tradeBusy())return;
    const path=$('ledger-path').value.trim();
    try{validateDerivationPath(path);}catch(e){message(e.message,'error');return;}
    forget();const active=new AbortController();controller=active;controls();
    const timeout=setTimeout(()=>active.abort(),180000);
    try{
      // Call synchronously inside this user gesture before any await.
      const address=await sdk.readLedgerAddress(path,{signal:active.signal,onStatus:s=>message(s)});
      if(active.signal.aborted)throw Error('Connection canceled.');
      account=address;accountPath=path;$('ledger-address').textContent=address;
      message('Address confirmed on Ledger. Device session released by the app; address retained only in this page.','ok');
    }catch(e){message(e.message||'Ledger connection failed.','error');}
    finally{clearTimeout(timeout);controller=null;controls();}
  });
  $('ledger-cancel').addEventListener('click',()=>{controller?.abort();message('Canceling Ledger operation…');});
  $('ledger-forget').addEventListener('click',()=>{if(tradeBusy())return;forget();message('Public address removed from this page.');});
  $('ledger-balances').addEventListener('click',async()=>{
    if(!account||!context||reading||controller)return;
    const t=++generation,ctx=context,who=account;reading=true;clearBalances();controls();
    message('Reading selected deployment balances from the configured RPC…');
    try{
      const data=await readAccount(ctx.config,ctx.s,who);
      if(t!==generation)return;
      const fields={'ledger-usdc':[data.usdc,6,6],'ledger-rusdc':[data.shares,18,8],'ledger-value':[data.value,6,6],'ledger-redeem':[data.maxRedeem,18,8],'ledger-withdraw':[data.maxWithdraw,6,6],'ledger-allowance':[data.allowance,6,6],'ledger-native':[data.native,18,8]};
      for(const [id,[v,d,p]] of Object.entries(fields))$(id).textContent=formatUnits(v,d,p);
      $('ledger-block').textContent='Block '+data.blockNumber+' · Chain '+data.chainId+(context?.s.blockHash!==data.blockHash?' · Previous block; refresh account balances.':'');
      message('Read-only account observation. No transaction or approval requested.','ok');
    }catch(e){if(t===generation)message('Account read failed: '+e.message,'error');}
    finally{if(t===generation){reading=false;controls();}}
  });
  window.addEventListener('pagehide',()=>{controller?.abort();forget();});
}
