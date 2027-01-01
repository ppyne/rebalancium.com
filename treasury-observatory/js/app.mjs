import {validateConfig,snapshot,rpc} from './rpc.mjs';
import {formatUnits,pct,pnl,reconcile,performance} from './analytics.mjs';
import * as history from './history.mjs';
import {drawChart} from './charts.mjs';
import {initLedgerPanel,setLedgerContext} from './ledger-panel.mjs';

const $=id=>document.getElementById(id);
const inputIds=['rpcUrl','chainId','observatory','refreshSeconds','blockTag'];
let config=null, current=null, rows=[], timer=null, epoch=0, busy=false, labels={}, recording=true, historyUsable=true;
function text(id,v){$(id).textContent=v;}
function status(msg,kind=''){text('status',msg);$('status').className='status '+kind;}
function controls(){for(const id of ['refresh','export','csv','clear'])$(id).disabled=(id==='refresh'?!config||busy:!current||busy);}
const short=a=>a.slice(0,8)+'…'+a.slice(-6);
const name=p=>labels[p.adapter]||short(p.adapter);
const fmt=(v,n=2)=>formatUnits(v,6,n);
const el=(tag,val,cls)=>{const e=document.createElement(tag);if(val!==undefined)e.textContent=val;if(cls)e.className=cls;return e;};
function resetView(){
  current=null;rows=[];for(const id of ['nav','share','liquid','idle','return','annual'])text(id,'—');
  text('liquid-ratio','Grouped automatic recall');text('idle-target','Target —');text('network','Not connected');text('samples','0 samples');text('position-count','0 positions');
  $('allocation').replaceChildren(el('p','No observation yet.','muted'));
  const tr=el('tr'),td=el('td','No observation yet.','muted');td.colSpan=7;tr.append(td);$('positions').replaceChildren(tr);
  $('alerts').replaceChildren(el('li','No observation yet.','muted'));$('details').replaceChildren(el('dt','Block'),el('dd','—'));
  text('period','At least two valid observations required; annualization requires seven days.');$('series').querySelectorAll('option[data-position]').forEach(x=>x.remove());$('series').value='share';drawChart($('chart'),[]);controls();
}
function render(s){
  const o=s.overview,p=s.positions;
  text('network','Chain '+o.chainId+' · '+s.blockTag);
  text('nav',fmt(o.vaultNAV));text('share',fmt(o.oneShareValue,6));text('liquid',fmt(o.availableLiquidity));text('idle',fmt(o.managerIdle));
  const ratio=o.availableLiquidity!==null&&o.vaultNAV!==null&&BigInt(o.vaultNAV)>0n?BigInt(o.availableLiquidity)*10000n/BigInt(o.vaultNAV):null;
  text('liquid-ratio',ratio===null?'Grouped automatic recall':pct(ratio)+' of vault NAV');
  text('idle-target','Target '+fmt(o.idleTarget)+' USDC');
  const alloc=$('allocation');alloc.replaceChildren();
  const idleWeight=o.managerNAV!==null&&BigInt(o.managerNAV)>0n?BigInt(o.managerIdle)*10000n/BigInt(o.managerNAV):null;
  for(const entry of [...p.map(x=>({name:name(x),actual:x.currentWeightBps,target:x.targetWeightBps})),{name:'Manager cash',actual:idleWeight,target:o.idleWeightBps}]){
    const row=el('div',undefined,'item'),label=el('div',entry.name,'alloc-name'),bar=el('div',undefined,'bar'),fill=el('span'),marker=el('i');
    if(entry.actual!==null){fill.style.width=Math.max(0,Math.min(100,Number(entry.actual)/100))+'%';bar.append(fill);}
    marker.style.left=Math.max(0,Math.min(100,Number(entry.target)/100))+'%';bar.append(marker);
    row.append(label,bar,el('div',pct(entry.actual)+' / '+pct(entry.target),'alloc-val'));alloc.append(row);
  }
  $('positions').replaceChildren();text('position-count',p.length+' positions');
  for(const x of p){
    const tr=el('tr'),id=el('td',name(x));id.title=x.adapter;id.append(el('small',short(x.adapter)));tr.append(id);
    const gain=pnl(x);
    for(const val of [fmt(x.nav),pct(x.currentWeightBps)+' / '+pct(x.targetWeightBps),fmt(x.liquid)+' / '+fmt(x.automaticLiquidity),fmt(x.supplied)+' / '+fmt(x.recalled)])tr.append(el('td',val));
    tr.append(el('td',gain===null?'—':(gain>0n?'+':'')+fmt(gain),gain===null?'':gain<0n?'negative':'positive'));
    tr.append(el('td',x.status==='1023'?'Complete':'Partial',x.status==='1023'?'positive':'warn'));
    $('positions').append(tr);
  }
  if(!p.length){const tr=el('tr'),td=el('td','No registered positions.','muted');td.colSpan=7;tr.append(td);$('positions').append(tr);}
  const alerts=reconcile(s);$('alerts').replaceChildren(...(alerts.length?alerts.map(a=>el('li',a,'warn')):[el('li','No monitored anomalies in this observation.','positive')]));
  $('details').replaceChildren();
  for(const [k,v] of Object.entries({'Chain / block':o.chainId+' / '+o.blockNumber,'Block hash':s.blockHash,'Timestamp':new Date(Number(o.timestamp)*1000).toISOString(),'Observatory':s.observatory,'Vault':o.vaultAddress,'Manager':o.managerAddress,'Underlying':o.underlying,'Governance':o.governance,'Executor':o.executor,'Guardian':o.guardian,'Config nonce':o.configurationNonce,'Total shares':formatUnits(o.totalShares,18,6),'Status mask':o.status})){
    $('details').append(el('dt',k),el('dd',v));
  }
  const choice=$('series').value; $('series').querySelectorAll('option[data-position]').forEach(x=>x.remove());
  for(const x of p){const option=el('option',name(x)+' cash-flow P/L');option.value='pnl:'+x.adapter;option.dataset.position='true';$('series').append(option);}
  if(Array.from($('series').options).some(x=>x.value===choice))$('series').value=choice;
  renderHistory();controls();
}
function renderHistory(){
  text('samples',rows.length+' samples');const p=performance(rows);
  const percent=n=>Number.isFinite(n)?(n*100).toFixed(3)+'%':'—';
  text('return',p?percent(p.period):'—');text('annual',p&&p.annual!==null?percent(p.annual):'—');
  text('period',p?'Blocks '+p.from+'–'+p.to+' · '+(p.seconds/86400).toFixed(2)+' days · Approximate share-price return, not a forecast.':'At least two valid observations required; annualization requires seven days.');
  drawChart($('chart'),rows.slice(-2000),$('series').value);
}
async function refresh(){
  if(!config||busy)return;
  const token=epoch,c=config,rec=recording;busy=true;controls();status('Reading selected block…');
  try{
    const s=await snapshot(c);if(token!==epoch)return;
    let historyWarning='';
    try{
      let existing=await history.list(s);
      // Verify the last stored block before extending a history. A detected
      // reorganization or chain reset requires explicit history clearing.
      const last=existing.at(-1);
      if(last){
        const previous=await rpc(c.rpcUrl,'eth_getBlockByNumber',['0x'+BigInt(last.overview.blockNumber).toString(16),false]);
        if(!previous||previous.hash?.toLowerCase()!==last.blockHash||BigInt(s.overview.blockNumber)<BigInt(last.overview.blockNumber)){
          historyUsable=false;historyWarning='Stored history may belong to a replaced chain; clear local history to resume recording.';existing=[];
        }
      }
      if(token!==epoch)return;
      if(rec&&historyUsable){await history.save(s);existing=await history.list(s);}
      if(token!==epoch)return;
      rows=historyUsable?existing:[];
      if(!rec&&!rows.some(x=>x.blockHash===s.blockHash))rows=[...rows,s];
    }catch{historyWarning='Local history unavailable or could not be verified; current observation only.';rows=[s];}
    if(token!==epoch)return;
    current=s;render(s);setLedgerContext(config,s);
    status('Block '+s.overview.blockNumber+' · '+new Date(s.observedAt).toLocaleTimeString()+(historyWarning?' · '+historyWarning:''),historyWarning||reconcile(s).length?'warn':'ok');
  }catch(e){if(token===epoch){setLedgerContext(null,null);status('Refresh failed: '+(e.message||'RPC unavailable')+(current?' — displayed values are stale.':''),'error');}}
  finally{if(token===epoch){busy=false;controls();}}
}
function stop(){setLedgerContext(null,null);epoch++;clearInterval(timer);timer=null;busy=false;config=null;historyUsable=true;}
$('config').addEventListener('submit',async e=>{
  e.preventDefault();let next;
  try{next=validateConfig({...Object.fromEntries(inputIds.map(id=>[id,$(id).value])),labels});}catch(err){status(err.message,'error');return;}
  stop();resetView();config=next;recording=$('record').checked;
  // No RPC URL is persisted: it could contain an API token in the path.
  try{localStorage.setItem('rebalancium-observatory-settings',JSON.stringify({chainId:config.chainId,observatory:config.observatory,refreshSeconds:config.refreshSeconds,blockTag:config.blockTag,record:recording}));}catch{}
  $('settings').hidden=true;controls();timer=setInterval(refresh,next.refreshSeconds*1000);await refresh();
});
$('settings-toggle').addEventListener('click',()=>{$('settings').hidden=!$('settings').hidden;});
$('disconnect').addEventListener('click',()=>{stop();resetView();status('Disconnected.');});
$('refresh').addEventListener('click',refresh);
$('clear').addEventListener('click',async()=>{
  if(!current||busy||!confirm('Delete recorded history for this deployment in this browser?'))return;
  const s=current,t=epoch;busy=true;controls();
  try{await history.clear(s);if(t!==epoch)return;rows=[];historyUsable=true;renderHistory();status('Local history cleared.','ok');}catch(e){if(t===epoch)status('Could not clear local history: '+e.message,'error');}finally{if(t===epoch){busy=false;controls();}}
});
function download(filename,content,type){const url=URL.createObjectURL(new Blob([content],{type})),a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
$('export').addEventListener('click',()=>{if(current)download('treasury-observations.json',JSON.stringify({schema:1,current,history:rows},null,2),'application/json');});
$('csv').addEventListener('click',()=>{if(!current)return;const data=rows.length?rows:[current],headers=['chainId','blockNumber','timestamp','blockHash','vaultNAV','oneShareValue','availableLiquidity','managerIdle','totalShares'];const lines=data.map(s=>headers.map(k=>k==='blockHash'?s.blockHash:s.overview[k]??'').join(','));download('treasury-observations.csv',[headers.join(','),...lines].join('\n')+'\n','text/csv');});
$('series').addEventListener('change',()=>drawChart($('chart'),rows.slice(-2000),$('series').value));
window.addEventListener('resize',()=>drawChart($('chart'),rows.slice(-2000),$('series').value));
async function init(){
  let c={rpcUrl:'http://127.0.0.1:18545',chainId:'31337',observatory:'',refreshSeconds:30,blockTag:'latest',labels:{}},saved={};
  try{const r=await fetch('config.json',{cache:'no-store'});if(r.ok)c={...c,...await r.json()};}catch{}
  try{saved=JSON.parse(localStorage.getItem('rebalancium-observatory-settings')||'{}');}catch{}
  labels=Object.fromEntries(Object.entries(c.labels||{}).filter(([,v])=>typeof v==='string').map(([k,v])=>[k.toLowerCase(),v]));
  for(const id of inputIds)$(id).value=saved[id]??c[id];
  $('record').checked=saved.record!==false;resetView();
}
initLedgerPanel();
init();

