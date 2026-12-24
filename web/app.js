"use strict";
const $ = id => document.getElementById(id);
let data = null, selected = 0, range = "all", busy = false, offline = true;
const money = v => v == null || !Number.isFinite(Number(v)) ? "—" : new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",minimumFractionDigits:2,maximumFractionDigits:4}).format(Number(v));
const pct = v => v == null || !Number.isFinite(Number(v)) ? "—" : Number(v).toFixed(2)+"%";
const num = (v, digits=2) => v == null || !Number.isFinite(Number(v)) ? "—" : Number(v).toFixed(digits);
const time = v => v ? v.replace("T"," ").replace("Z","") : "—";
const label = s => (s || "unknown").replace(/^paper-/,"").replace(/[-_]/g," ");
function node(tag,text,cls) {
  const e=document.createElement(tag); if(text!=null)e.textContent=text; if(cls)e.className=cls; return e;
}
function badge(e,state) {
  e.textContent=label(state);
  e.className="pill "+(["ready","healthy","open","sufficient"].includes(state)?"good":["degraded","fallback","partial","pending","stale","initializing"].includes(state)?"warn":["halted","unavailable","revised","offline","insufficient"].includes(state)?"bad":"neutral");
}
function metric(dl,key,value) {
  const wrap=node("div",null,"metric");
  wrap.append(node("dt",key),node("dd",value));dl.append(wrap);
}
function row(tbody,values) {
  const tr=node("tr"); values.forEach(v=>tr.append(node("td",v))); tbody.append(tr);
}
function empty(tbody,message,count) {
  const tr=node("tr"),td=node("td",message,"muted"); td.colSpan=count;tr.append(td);tbody.append(tr);
}
function sign(v){return v>0?"positive":v<0?"negative":"muted";}
function signed(v){return v==null?"—":(v>0?"+":"")+pct(v);}
function accountState(s) {
  return !s.available?"unavailable":s.status?.state==="halted"?"halted":s.stale||s.worker_stale?"stale":!s.snapshot_ready?"initializing":s.status?.state||"unknown";
}
function renderAccounts(){
  const target=$("accounts");target.replaceChildren();
  data.sessions.forEach((s,i)=>{
    const card=node("button",null,"account-card"+(i===selected?" selected":""));
    card.type="button";card.setAttribute("aria-pressed",String(i===selected));
    card.addEventListener("click",()=>{selected=i;renderAccounts();renderAccount();renderAudit();renderWatch();});
    const head=node("div",null,"account-head"),status=node("span");
    badge(status,accountState(s));head.append(node("span",label(s.name),"account-name"),status);card.append(head);
    if(!s.available){card.append(node("p",s.error,"muted small"));target.append(card);return;}
    card.append(node("div",money(s.metrics.final_usd),"amount"),node("span",signed(s.metrics.return_pct)+ " since inception",sign(s.metrics.return_pct)));
    const meta=node("div",null,"account-sub");
    meta.append(node("span","Profile: "+label(s.active_profile)),node("span","Cash APY: "+pct(s.cash_apy)),node("span","Trades: "+s.metrics.trades));
    card.append(meta);
    if(s.requested_profile!==s.active_profile)card.append(node("div","Pending profile: "+label(s.requested_profile),"muted small"));
    target.append(card);
  });
}
function canvasSetup(id){
  const c=$(id),r=c.getBoundingClientRect(),d=Math.min(window.devicePixelRatio||1,2);
  c.width=Math.max(1,Math.round(r.width*d)); c.height=Math.max(1,Math.round(r.height*d));
  const ctx=c.getContext("2d");ctx.scale(d,d);return {ctx,w:r.width,h:r.height};
}
function drawEquity(s){
  const {ctx,w,h}=canvasSetup("equity-chart");
  ctx.font="11px system-ui";ctx.fillStyle="#91a1b0";
  if(!s?.available||!s.equity.length){ctx.fillText("No portfolio observations",16,24);return;}
  const last=Date.parse(s.equity.at(-1).timestamp),points=s.equity.filter(p=>range==="all"||Date.parse(p.timestamp)>=last-Number(range)*3600000);
  const a=Date.parse(points[0].timestamp),b=last;
  let min=Math.min(...points.map(p=>p.nav)),max=Math.max(...points.map(p=>p.nav));
  const pad=Math.max((max-min)*.12,Math.abs(max)*.001,.001);min-=pad;max+=pad;
  const left=65,right=w-15,top=13,bottom=h-28;
  if(right<=left)return;
  const x=t=>left+(b===a?.5:(t-a)/(b-a))*(right-left);
  const y=v=>bottom-(v-min)/(max-min)*(bottom-top);
  ctx.strokeStyle="#283845";ctx.lineWidth=1;
  for(let i=0;i<5;i++){
    const v=min+(max-min)*i/4,yy=y(v);
    ctx.beginPath();ctx.moveTo(left,yy);ctx.lineTo(right,yy);ctx.stroke();
    ctx.fillStyle="#91a1b0";ctx.textAlign="right";ctx.fillText(money(v),left-6,yy+4);
  }
  ctx.textAlign="left";ctx.fillText(new Date(a).toISOString().slice(5,16).replace("T"," "),left,bottom+20);
  if(a!==b){ctx.textAlign="right";ctx.fillText(new Date(b).toISOString().slice(5,16).replace("T"," "),right,bottom+20);}
  ctx.textAlign="left";ctx.strokeStyle="#52d8b0";ctx.lineWidth=2;
  if(points.length>1){
    const gradient=ctx.createLinearGradient(0,top,0,bottom);
    gradient.addColorStop(0,"#52d8b038");gradient.addColorStop(1,"#52d8b003");
    ctx.beginPath();ctx.moveTo(x(a),bottom);
    points.forEach(p=>ctx.lineTo(x(Date.parse(p.timestamp)),y(p.nav)));
    ctx.lineTo(x(b),bottom);ctx.closePath();ctx.fillStyle=gradient;ctx.fill();
    ctx.beginPath();points.forEach((p,i)=>{const xx=x(Date.parse(p.timestamp)),yy=y(p.nav);if(i)ctx.lineTo(xx,yy);else ctx.moveTo(xx,yy);});ctx.stroke();
  }
  ctx.beginPath();ctx.arc(x(b),y(points.at(-1).nav),4,0,Math.PI*2);ctx.fillStyle="#52d8b0";ctx.fill();
}
function drawAllocation(s){
  const {ctx,w,h}=canvasSetup("allocation-chart");
  if(!s?.available)return;
  const colors={cash:"#52d8b0",BTC:"#e8ab68",ETH:"#70a6ed"};
  const r=Math.min(w/2-8,h/2-8,62),cx=w/2,cy=h/2;
  if(r<=0)return;
  let angle=-Math.PI/2;
  for(const key of ["cash","BTC","ETH"]){
    const n=Math.max(0,s.allocation[key]||0),next=angle+n/100*Math.PI*2;
    if(n){ctx.strokeStyle=colors[key];ctx.lineWidth=13;ctx.beginPath();ctx.arc(cx,cy,r-7,angle,next);ctx.stroke();}
    angle=next;
  }
  ctx.fillStyle="#e7eef4";ctx.textAlign="center";ctx.font="bold 21px system-ui";ctx.fillText(pct(s.metrics.final_risky_pct),cx,cy+2);
  ctx.fillStyle="#91a1b0";ctx.font="11px system-ui";ctx.fillText("Risky assets",cx,cy+19);
}
function renderAccount(){
  const s=data?.sessions[selected];
  const metrics=$("metrics"),legend=$("allocation-legend"),decisions=$("decision-rows"),trades=$("trade-rows");
  [metrics,legend,decisions,trades].forEach(e=>e.replaceChildren());
  $("chart-title").textContent=s?label(s.name)+" · value":"Portfolio value";
  $("decision-account").textContent=s?label(s.name):"";
  if(!s?.available){
    $("chart-subtitle").textContent="Session unavailable";$("nav-value").textContent="—";$("nav-return").textContent="—";$("nav-return").className="muted";
    $("chart-caption").textContent="No validated observations.";badge($("active-profile"),"unavailable");
    $("latest-decision").textContent="No transaction or decision data available.";$("trade-count").textContent="—";
    empty(decisions,"No data",7);empty(trades,"No data",6);drawEquity(s);drawAllocation(s);return;
  }
  $("chart-subtitle").textContent="Last close "+time(s.last_close)+" UTC"+(s.stale?" · stale":"");
  $("nav-value").textContent=money(s.metrics.final_usd);$("nav-return").textContent=signed(s.metrics.return_pct);$("nav-return").className=sign(s.metrics.return_pct);
  badge($("active-profile"),s.active_profile);
  $("chart-caption").textContent=s.equity_count+" hourly observations · USD equivalent"+(s.equity_count>s.equity.length?" · older points sampled":"");
  for(const k of ["cash","BTC","ETH"]){
    const item=node("div",null,"legend-item"),dot=node("span",null,"dot "+k);
    item.append(dot,node("span",k==="cash"?"Cash":k),node("strong",pct(s.allocation[k])));legend.append(item);
  }
  metric(metrics,"Cash balance",money(s.metrics.final_cash));metric(metrics,"Max drawdown",pct(s.metrics.max_drawdown_pct));
  metric(metrics,"Fees paid",money(s.metrics.fees_usd));metric(metrics,"Cash APY (hypothetical)",pct(s.cash_apy));
  metric(metrics,"Fixed / variable fee",money(s.fixed_fee)+" / "+num(s.fee_bps,1)+" bps");
  metric(metrics,"Missed close hours",String(s.skipped_hours));metric(metrics,"Requested profile",label(s.requested_profile));
  if(s.status?.error)metric(metrics,"Last error",s.status.error);
  const last=s.decisions[0];
  $("latest-decision").textContent=last?
    (last.skipped?"Latest scheduled execution was skipped. ":last.gate_open?"Latest market gate is open. ":"Latest market gate is closed. ")
    +"Risky target "+pct(last.target_risky)+". Actual fills depend on the execution rules; see the trade journal."
    :"Waiting for the first scheduled decision.";
  s.decisions.forEach(d=>row(decisions,[time(d.signal_timestamp),label(d.profile),pct(d.breadth),d.gate_open?"Open":"Closed",pct(d.target_risky),pct(d.forecast_vol),d.skipped?"Skipped":"Evaluated"]));
  if(!s.decisions.length)empty(decisions,"No scheduled decision recorded yet.",7);
  $("trade-count").textContent=s.metrics.trades+" executed legs";
  s.trades.forEach(t=>row(trades,[time(t.timestamp),t.asset,label(t.side),money(t.notional),money(t.fee),pct(t.target_weight_pct)]));
  if(!s.trades.length)empty(trades,"No simulated transactions yet.",6);
  drawEquity(s);drawAllocation(s);
}
function renderMarket(){
  const m=data.market,providers=$("providers"),metrics=$("market-metrics"),rows=$("market-rows"),events=$("event-rows");
  [providers,metrics,rows,events].forEach(e=>e.replaceChildren());
  if(!m.available){badge($("market-status"),"unavailable");$("market-note").textContent=m.error;empty(rows,"No market observations.",5);empty(events,"No events.",5);return;}
  const last=m.latest;badge($("market-status"),last.stale?"stale":last.state);
  $("market-note").textContent="Shadow monitor · "+time(last.target_close)+" UTC · "+label(last.reason)+" · reference "+(last.reference_usable_now?label(last.selected_provider):"not usable now");
  for(const n of ["binance","bybit","okx"]){
    const p=last.providers[n],card=node("div",null,"provider"),head=node("div",null,"provider-title"),state=node("span");
    badge(state,p.state);head.append(node("strong",n),state);card.append(head,node("p",num(p.elapsed_ms/1000,2)+" s · clock "+num(p.clock_skew_seconds,3)+" s","muted"));
    Object.entries(p.errors||{}).forEach(([k,v])=>card.append(node("p",k+": "+v,"muted")));providers.append(card);
  }
  metric(metrics,"Usable hour coverage",pct(m.coverage_pct));metric(metrics,"Observed hours",m.observed_hours+" / "+m.expected_hours);
  metric(metrics,"Total polls",Object.values(m.poll_states).reduce((a,b)=>a+b,0));metric(metrics,"Halted polls",m.poll_states.halted||0);
  for(const asset of ["BTC","ETH","BNB","SOL"]){
    const deviations=Object.values(last.pairs).map(p=>p.deviation_bps[asset]).filter(v=>v!=null);
    row(rows,[asset,...["binance","bybit","okx"].map(n=>last.providers[n].prices[asset]??"—"),deviations.length?num(Math.max(...deviations),3)+" bps":"—"]);
  }
  m.events.forEach(e=>row(events,[time(e.timestamp),label(e.component),label(e.previous),label(e.current),e.reason]));
  if(!m.events.length)empty(events,"No events.",5);
}
function renderAudit(){
  const s=data?.sessions[selected],a=s?.data_audit,metrics=$("audit-metrics"),rows=$("audit-rows");
  metrics.replaceChildren();rows.replaceChildren();
  $("audit-account").textContent=s?label(s.name):"";
  if(!a?.available){
    $("audit-note").textContent=a?.error||"No validated session or monitor data.";
    empty(rows,"Comparison unavailable.",6);return;
  }
  $("audit-note").textContent="Retrospective only · up to 168 committed closes (excluding warm-up) · latest monitor poll per close. A timely reference was seen within 10 minutes, not necessarily before the paper decision.";
  metric(metrics,"Compared closes",a.compared_hours+" / "+a.hours);
  metric(metrics,"Within monitor tolerance",String(a.agree));
  metric(metrics,"Divergent closes",String(a.divergent));
  metric(metrics,"Comparison coverage",pct(a.comparison_coverage_pct));
  metric(metrics,"Missing monitor closes",String(a.missing));
  metric(metrics,"Halted latest poll",String(a.halted));
  metric(metrics,"Timely reference seen",a.timely_reference_hours+" / "+a.hours);
  metric(metrics,"Binance mismatches",a.binance_mismatch_hours+" / "+a.binance_comparable_hours+" comparable");
  metric(metrics,"Worst reference deviation",a.max_deviation_bps==null?"—":num(a.max_deviation_bps,3)+" bps");
  a.rows.forEach(r=>row(rows,[time(r.timestamp),label(r.status),r.reference||"—",
    r.max_deviation_bps==null?"—":num(r.max_deviation_bps,3)+" bps",
    r.timely_at?time(r.timely_at):"—",r.binance_exact==null?"—":r.binance_exact?"Yes":"No"]));
  if(!a.rows.length)empty(rows,"No committed closes yet.",6);
}
function renderWatch(failed=offline){
  const s=data?.sessions[selected],w=s?.decision_watch,metrics=$("watch-metrics"),legs=$("watch-legs"),trends=$("watch-trends");
  [metrics,legs,trends].forEach(e=>e.replaceChildren());
  const messages={waiting:"Waiting for the first scheduled paper decision.",
    cash_wait:"Paper portfolio remains in cash. The entry gate is closed.",
    no_trade:"The latest paper decision did not produce a simulated trade.",
    skipped:"The latest scheduled paper execution was skipped.",
    paper_trade:"The latest paper decision produced simulated trade legs.",
    data_unavailable:"Data unavailable, stale or not reconciled. No current decision can be inferred."};
  let state=failed||!w?.available?"data_unavailable":w.status;
  const status=$("watch-status");status.textContent=label(state);
  status.className="pill "+(state==="data_unavailable"?"bad":state==="skipped"?"warn":state==="paper_trade"&&w.recent?"good":"neutral");
  $("watch-message").textContent=messages[state]||(w?.error||"No data.");
  $("watch-trade-note").textContent="Historical simulated fills only; not live quotes or orders. Actual holdings and network fees are not known.";
  if(!w?.available){empty(legs,"No verified paper legs.",6);empty(trends,"No evaluated signal.",6);return;}
  metric(metrics,"Entry confirmations",w.confirmation_count==null?"Gate open":w.confirmation_count+" / "+w.confirmation_required);
  metric(metrics,"Next scheduled signal (UTC)",time(w.next_signal));
  metric(metrics,"Next scheduled paper fill check (UTC)",time(w.next_execution));
  if(w.latest){
    metric(metrics,"Last signal (UTC)",time(w.latest.signal_timestamp));
    metric(metrics,"Last evaluation (UTC)",time(w.latest.timestamp));
    metric(metrics,"Risk target",pct(w.latest.target_risky));
    if(w.legs.length)metric(metrics,"Paper event",w.recent&&state==="paper_trade"?"Recent (within 10 min)":"Historical");
  }
  w.legs.forEach(r=>row(legs,[r.asset,label(r.side),money(r.notional),money(r.price),money(r.fee),pct(r.target_weight_pct)]));
  if(!w.legs.length)empty(legs,"No legs at the latest evaluated decision.",6);
  w.trends.forEach(r=>row(trends,[r.asset,money(r.close),money(r.sma),signed(r.gap_pct),signed(r.momentum_pct),r.bullish?"Favourable":"Unfavourable"]));
  if(!w.trends.length)empty(trends,"No evaluated signal.",6);
  if(w.trend_consistent===false)$("watch-trade-note").textContent="Derived regime does not reconcile with the engine. Historical fills only.";
}
function renderWallets(){
  const wallets=data?.wallets||[];
  $("wallets").hidden=!wallets.length;
  $("wallet-link").hidden=!wallets.length;
  const list=$("wallet-list");list.replaceChildren();
  wallets.forEach(w=>{
    const card=node("article",null,"panel"),head=node("div",null,"panel-heading"),status=node("span");
    badge(status,!w.available?"unavailable":offline?"offline":w.status.state==="halted"?"halted":w.stale?"stale":w.status.state);
    head.append(node("h2",label(w.name)),status);card.append(head);
    if(!w.available){card.append(node("p",w.error,"muted small"));list.append(card);return;}
    card.append(node("p",label(w.network)+" · Profile preference: "+label(w.profile)));
    card.append(node("p","Selected assets: "+w.bitcoin_token+" · "+w.ethereum_token+" · "+w.reserve,"muted small"));
    const dl=node("dl",null,"metrics");
    for(const asset of w.observed_assets){
      const role=asset==="ETH"?(w.native_eth_reserved_only?" (gas reserve)":" (legacy native ETH)"):
        [w.bitcoin_token,w.ethereum_token,w.reserve].includes(asset)?" (selected)":" (observed only)";
      metric(dl,asset+role,w.snapshot?.balances[asset]??"—");
    }
    card.append(dl);
    if(w.snapshot)card.append(node("p","Block "+w.snapshot.block+" · "+new Date(w.snapshot.timestamp*1000).toISOString()+" · Unfinalized","muted small"));
    card.append(node("p","Registered token inventory only. Live portfolio strategy not connected.","muted small"));
    const v=w.valuation||{state:"not_configured"},latest=v.latest;
    card.append(node("h3","Wallet valuation"));
    const vs=node("span");
    badge(vs,offline?"offline":v.state);card.append(vs);
    if(latest){
      const vm=node("dl",null,"metrics");
      const current=!offline&&!v.stale&&v.state==="ready";
      metric(vm,"Observed inventory value",money(latest.total_usd));
      metric(vm,"Selected asset value",money(latest.selected_usd));
      metric(vm,"Native gas value",money(latest.gas_usd));
      if(latest.missing.length)metric(vm,"Priced subtotal only",money(latest.subtotal_usd));
      metric(vm,"Baseline value",money(v.baseline_usd));
      metric(vm,"Confirmed deposits",money(v.confirmed_deposits_usd));
      metric(vm,"Confirmed withdrawals",money(v.confirmed_withdrawals_usd));
      metric(vm,"Unreconciled movements",String(v.pending_movements));
      metric(vm,"Estimated net gain / loss",current?money(v.estimated_pnl_usd):"—");
      card.append(vm);
      if(!current)card.append(node("p","Incomplete or stale valuation; do not rely on these amounts.","muted small"));
      if(latest.missing.length)card.append(node("p","Missing prices: "+latest.missing.join(", "),"muted small"));
      card.append(node("p","USD marks: "+v.source+" · "+new Date(latest.timestamp*1000).toISOString()+" · Unfinalized balance snapshot","muted small"));
      const allocation=node("dl",null,"metrics");
      for(const [asset,value] of Object.entries(latest.values_usd)){
        if(Number(latest.balances[asset])===0)continue;
        const weight=latest.total_usd!=null&&Number(latest.total_usd)>0?" · "+pct(100*Number(value)/Number(latest.total_usd)):"";
        metric(allocation,asset,money(value)+weight);
      }
      card.append(allocation);
      if(v.pending_movements)card.append(node("p","Net gain withheld until external flows are reconciled. Use the local valuation CLI.","muted small"));
      card.append(node("h3","Detected balance movements"));
      if(!v.movements.length)card.append(node("p","No changes detected since monitoring began.","muted small"));
      for(const m of v.movements.slice(0,8)){
        const line=node("p",new Date(m.timestamp*1000).toISOString()+" · Block "+m.block+" · "+label(m.kind)+" · "+(m.reconciled?"reconciled":"unreconciled"),"small");
        card.append(line,node("p",Object.entries(m.changes).map(([a,d])=>a+" "+(Number(d)>0?"+":"")+d).join(" · "),"muted small"));
      }
      card.append(node("h3","Recent valuation history"));
      const values=node("dl",null,"metrics");
      for(const h of v.history.slice(-6).reverse())metric(values,new Date(h.timestamp*1000).toISOString(),money(h.total_usd));
      card.append(values);
      card.append(node("p","Balance changes are net observed movements, not proven deposits or withdrawals. Activity between observations may be missed.","muted small"));
    }
    if(v.status?.reason)card.append(node("p",v.status.reason,"muted small"));
    const gas=w.gas||{state:"not_configured"},g=gas.snapshot;
    card.append(node("h3","Gas reserve"));
    const gs=node("span");
    badge(gs,offline?"offline":gas.state);card.append(gs);
    if(g){
      const metrics=node("dl",null,"metrics");
      metric(metrics,"Native ETH",g.balance_eth);
      metric(metrics,"Planning reserve (ETH)",g.budget_eth);
      metric(metrics,"Estimated shortfall (ETH)",g.shortfall_eth);
      metric(metrics,"Estimated ETH per operation",g.per_tx_eth);
      metric(metrics,"Estimated operations with safety margin",String(g.planning_operations));
      card.append(metrics);
      card.append(node("p","Planning estimate · "+gas.config.operations+" operations · "+gas.config.safety+"× safety · "+new Date(g.timestamp*1000).toISOString()+" · Not a swap quote.","muted small"));
    }
    if(gas.state==="unavailable"&&g)card.append(node("p","Previous estimate retained; do not rely on it.","muted small"));
    if(gas.status?.error)card.append(node("p",gas.status.error,"muted small"));
    if(gas.status?.mail_error)card.append(node("p",gas.status.mail_error,"muted small"));
    if(gas.notifications_enabled)card.append(node("p","Gas email alerts enabled"+(gas.alert_state==="pending"?" · Pending submission":""),"muted small"));
    if(w.status.provider)card.append(node("p","RPC: "+w.status.provider,"muted small"));
    for(const a of w.status.fallback_attempts||[])card.append(node("p",a.provider+" · "+a.stage+" · "+a.reason,"muted small"));
    if(w.status.error)card.append(node("p",w.status.error,"muted small"));
    list.append(card);
  });
}
async function refresh(){
  if(busy)return;busy=true;$("refresh").disabled=true;
  try{
    const response=await fetch("/api/dashboard",{cache:"no-store"});
    if(!response.ok)throw Error("HTTP "+response.status);
    data=await response.json();offline=false;if(selected>=data.sessions.length)selected=0;
    $("version").textContent=data.version;$("updated").textContent="Updated "+time(data.generated_at)+" UTC";
    badge($("connection"),"connected");
    $("notice").className="notice";
    $("notice").textContent="Paper simulations and optional read-only wallet observations · No orders or signing. Refreshes every 30 seconds.";
    renderAccounts();renderAccount();renderMarket();renderAudit();renderWatch();renderWallets();
  }catch(err){
    offline=true;
    badge($("connection"),"offline");$("notice").className="notice error";
    $("notice").textContent="Dashboard refresh failed: "+err.message+(data?". Showing previous, potentially stale observations.":"");
    renderWatch(true);renderWallets();
  }finally{busy=false;$("refresh").disabled=false;}
}
$("refresh").addEventListener("click",refresh);
document.querySelectorAll("[data-range]").forEach(b=>b.addEventListener("click",()=>{
  range=b.dataset.range;document.querySelectorAll("[data-range]").forEach(x=>{x.classList.toggle("selected",x===b);x.setAttribute("aria-pressed",String(x===b));});
  if(data)drawEquity(data.sessions[selected]);
}));
document.querySelectorAll("nav a").forEach(a=>a.addEventListener("click",()=>{document.querySelectorAll("nav a").forEach(x=>x.classList.toggle("nav-active",x===a));}));
window.addEventListener("resize",()=>{if(data){drawEquity(data.sessions[selected]);drawAllocation(data.sessions[selected]);}});
document.addEventListener("visibilitychange",()=>{if(!document.hidden){renderWatch(true);refresh();}});
refresh();setInterval(()=>{if(!document.hidden)refresh();},30000);
