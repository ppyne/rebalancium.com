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
  e.className="pill "+(["ready","healthy","open","sufficient"].includes(state)?"good":["degraded","fallback","partial","pending","stale","initializing","catching_up","waiting_finality"].includes(state)?"warn":["halted","unavailable","revised","offline","insufficient"].includes(state)?"bad":"neutral");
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
let walletSelected=null, walletFilter="all";
const walletDate=t=>t==null?"—":new Date(t*1000).toISOString().slice(0,19).replace("T"," ")+" UTC";
function walletState(w){return !w.available?"unavailable":offline?"offline":w.status.state==="halted"?"halted":w.stale?"stale":w.valuation?.state||w.status.state;}
function walletPanel(title,state){
  const card=node("article",null,"panel"),h=node("div",null,"panel-heading");
  h.append(node("h2",title));if(state){const badgeEl=node("span");badge(badgeEl,offline?"offline":state);h.append(badgeEl);}
  card.append(h);return card;
}
function walletTable(card,headers,rows,emptyMessage){
  const wrap=node("div",null,"table-wrap"),table=node("table"),thead=node("thead"),tr=node("tr"),body=node("tbody");
  headers.forEach(h=>tr.append(node("th",h)));thead.append(tr);table.append(thead,body);wrap.append(table);card.append(wrap);
  rows.forEach(values=>{const r=node("tr");values.forEach(v=>{const cell=node("td");if(v instanceof Node)cell.append(v);else cell.textContent=v??"—";r.append(cell);});body.append(r);});
  if(!rows.length)empty(body,emptyMessage,headers.length);
}
function walletHistory(v){
  const canvas=$("wallet-value-chart");if(!canvas||canvas.clientWidth===0)return;
  const {ctx,w,h}=canvasSetup("wallet-value-chart"),points=v?.history||[],valid=points.filter(p=>p.total_usd!=null&&Number.isFinite(Number(p.total_usd)));
  ctx.font="11px system-ui";ctx.fillStyle="#91a1b0";
  if(!valid.length){ctx.fillText("No complete valuations",14,24);return;}
  const a=points[0].timestamp,b=points.at(-1).timestamp;
  let min=Math.min(...valid.map(p=>Number(p.total_usd))),max=Math.max(...valid.map(p=>Number(p.total_usd)));
  const pad=Math.max((max-min)*.12,Math.abs(max)*.001,.001);min-=pad;max+=pad;
  const left=65,right=w-12,top=12,bottom=h-28;
  if(right<=left)return;
  const x=t=>left+(a===b?.5:(t-a)/(b-a))*(right-left);
  const y=n=>bottom-(n-min)/(max-min)*(bottom-top);
  for(let i=0;i<5;i++){const value=min+(max-min)*i/4,yy=y(value);ctx.strokeStyle="#283845";ctx.beginPath();ctx.moveTo(left,yy);ctx.lineTo(right,yy);ctx.stroke();ctx.fillStyle="#91a1b0";ctx.textAlign="right";ctx.fillText(money(value),left-6,yy+4);}
  ctx.textAlign="left";ctx.fillText(walletDate(a).slice(5,16),left,bottom+20);if(b!==a){ctx.textAlign="right";ctx.fillText(walletDate(b).slice(5,16),right,bottom+20);}
  ctx.strokeStyle="#52d8b0";ctx.lineWidth=2;ctx.beginPath();let open=false,prev=null;
  for(const p of points){if(p.total_usd==null){open=false;prev=null;continue;}const xx=x(p.timestamp),yy=y(Number(p.total_usd));if(open&&p.timestamp-prev<=900)ctx.lineTo(xx,yy);else ctx.moveTo(xx,yy);open=true;prev=p.timestamp;}
  ctx.stroke();ctx.fillStyle="#52d8b0";for(const p of valid){ctx.beginPath();ctx.arc(x(p.timestamp),y(Number(p.total_usd)),2,0,Math.PI*2);ctx.fill();}
}
function deltaText(changes){return Object.entries(changes||{}).map(([a,d])=>a+" "+(Number(d)>0?"+":"")+d).join(" · ")||"—";}
function renderWallets(){
  const wallets=data?.wallets||[];
  $("wallet-link").hidden=!wallets.length;
  const list=$("wallet-list"),detail=$("wallet-detail");list.replaceChildren();detail.replaceChildren();
  if(!wallets.length){detail.append(node("p","No self-custody sessions configured.","muted"));return;}
  if(!wallets.some(w=>w.name===walletSelected))walletSelected=wallets[0].name;
  wallets.forEach(w=>{
    const card=node("button",null,"account-card"+(w.name===walletSelected?" selected":""));card.type="button";card.setAttribute("aria-pressed",String(w.name===walletSelected));
    card.addEventListener("click",()=>{walletSelected=w.name;walletFilter="all";renderWallets();});
    const head=node("div",null,"account-head"),status=node("span");badge(status,walletState(w));head.append(node("span",label(w.name),"account-name"),status);card.append(head);
    if(w.available){card.append(node("div",money(w.valuation?.latest?.total_usd),"amount"),node("p",label(w.network)+" · "+label(w.profile),"muted small"));if(walletState(w)!=="ready")card.append(node("span","Last observation / incomplete","muted small"));}
    else card.append(node("p",w.error,"muted small"));list.append(card);
  });
  const w=wallets.find(x=>x.name===walletSelected);if(!w?.available)return;
  const v=w.valuation||{state:"not_configured"},latest=v.latest,gas=w.gas||{state:"not_configured"},g=gas.snapshot,ledger=w.ledger||{state:"not_configured"};
  const head=node("div",null,"wallet-detail-heading"),heading=node("div");heading.append(node("h2",label(w.name)),node("p",label(w.network)+" · "+label(w.profile)+" · "+[w.bitcoin_token,w.ethereum_token,w.reserve].join(" / "),"muted small"));
  head.append(heading,node("span","Read-only wallet","pill neutral"));detail.append(head);
  const advisor=w.advisor||{state:"not_configured"},ad=walletPanel("Portfolio advisor · shadow",advisor.state);
  const actionState=offline?"Observation offline":advisor.state==="proposal"?"Indicative allocation change":
    advisor.state==="waiting"?"No action proposed":advisor.state==="blocked"?"No action — advisor blocked":
    advisor.state==="stale"?"No action — evaluation expired":"No current proposal";
  ad.append(node("h3",actionState,"advisor-action "+(!offline&&advisor.state==="proposal"?"positive":"muted")));
  ad.append(node("p",advisor.reason||"Initialize the local advisor to evaluate the selected wallet.","small"));
  const advice=node("dl",null,"market-metrics metrics");
  metric(advice,"Profile",label(advisor.profile||w.profile));
  metric(advice,"Market gate",advisor.signal?advisor.signal.gate_open?"Open":"Closed":"—");
  metric(advice,"Signal (UTC)",walletDate(advisor.signal?.signal));
  metric(advice,"Expiry (UTC)",walletDate(advisor.expires_at));
  metric(advice,"Estimated friction",money(advisor.estimated_cost_usd));
  metric(advice,"Email alerts",advisor.notifications_enabled?"Enabled":"Not configured");
  ad.append(advice);
  const usable=!offline&&advisor.state==="proposal";
  if(advisor.targets_bps){
    walletTable(ad,["Asset","Current weight","Indicative target","Indicative change"],Object.entries(advisor.targets_bps).map(([asset,target])=>
      [asset,pct(advisor.actual_pct?.[asset]),pct(target/100),usable&&advisor.legs_cents?.[asset]!=null?money(advisor.legs_cents[asset]/100):"—"]),"No allocation evaluated.");
  }
  if(w.declared_reserve){
    const funding=node("dl",null,"metrics");
    metric(funding,"Real USDC in wallet",money(advisor.wallet_usdc_usd));
    metric(funding,"Declared external reserve",money(advisor.declared_reserve_usd));
    metric(funding,"Funding required (estimated USDC)",usable?String(advisor.funding_required_usdc??"—"):"—");
    ad.append(funding);
    if(usable&&Number(advisor.funding_required_usd)>0)ad.append(node("p","Conditional only: bring real USDC into this wallet and burn matching rUSDC, then reconcile and refresh. Do not trade on this proposal until funded.","wallet-warning"));
  }
  if(advisor.mail_error)ad.append(node("p",advisor.mail_error,"wallet-warning"));
  ad.append(node("p","Experimental shadow calculation. No executable quote, order, signing or automatic investment. Review all costs before acting.","muted small"));detail.append(ad);
  const grids=node("div",null,"detail-grid wallet-grid");
  const value=walletPanel("Portfolio value",v.state),current=!offline&&!v.stale&&v.state==="ready";
  value.append(node("div",money(latest?.total_usd),"amount"),node("p",latest?(w.declared_reserve?"Observed inventory + declared reserve · ":"Observed inventory · ")+walletDate(latest.timestamp):"Waiting for a complete valuation","muted small"));
  const c=node("canvas");c.id="wallet-value-chart";c.setAttribute("role","img");c.setAttribute("aria-label","Recent registered inventory and declared reserve values");value.append(c,node("p","Recent observations · includes deposits and withdrawals; not investment performance.","muted small"));
  if(!current&&latest)value.append(node("p","Stale or incomplete valuation. Last recorded amounts only.","wallet-warning"));
  if(v.status?.reason)value.append(node("p",v.status.reason,"wallet-warning"));
  const accounting=walletPanel("Capital accounting",v.pending_movements?"pending":v.state);
  const am=node("dl",null,"metrics");
  metric(am,"Initial observed value",money(v.baseline_usd));metric(am,"Confirmed deposits",money(v.confirmed_deposits_usd));metric(am,"Confirmed withdrawals",money(v.confirmed_withdrawals_usd));metric(am,"Estimated net gain / loss",current?money(v.estimated_pnl_usd):"—");metric(am,"Unreconciled movements",String(v.pending_movements??"—"));metric(am,"Selected asset value",money(latest?.selected_usd));metric(am,"Native gas value",money(latest?.gas_usd));const ref=v.capital_reference||{};
  metric(am,"Flow-adjusted selected return",current&&ref.state==="ready"?pct(ref.return_pct):"—");
  metric(am,"Flow-adjusted drawdown",current&&ref.state==="ready"?pct(ref.drawdown_pct):"—");
  metric(am,"Adjusted protection peak",current&&ref.state==="ready"?money(ref.peak_usd):"—");
  metric(am,"Finalized microcredits",String(ref.auto_microcredits??"—"));
  metric(am,"Provisional credits",ref.state==="ready"?String(ref.provisional_usd)+" USD":"—");
  accounting.append(am);
  if(ref.state==="blocked"&&ref.reason)accounting.append(node("p",ref.reason+(ref.ambiguous_block?" · block "+ref.ambiguous_block:""),"wallet-warning"));
  if(ref.provisional_count)accounting.append(node("p","Small provisional USDC inflows await finalized journal evidence; excluded from new risk sizing.","muted small"));
  if(v.pending_movements)accounting.append(node("p","Net gain withheld until external flows are reconciled via the local CLI.","wallet-warning"));
  grids.append(value,accounting);detail.append(grids);
  const assets=walletPanel("Assets & allocation",v.state);
  const colors=["#52d8b0","#70a6ed","#e8ab68","#9d91e9","#c2a8eb","#ed9d94","#81bfd2"];
  const bar=node("div",null,"wallet-allocation");const total=latest?.total_usd==null?null:Number(latest.total_usd);
  if(total>0){for(const [i,a] of w.observed_assets.entries()){const amount=latest.values_usd[a];if(Number(amount)>0){const part=node("div");part.style.width=(100*Number(amount)/total)+"%";part.style.backgroundColor=colors[i%colors.length];part.title=a+" "+pct(100*Number(amount)/total);bar.append(part);}}assets.append(bar);}
  walletTable(assets,["Asset","Role","Balance","USD price","USD value","Weight"],w.observed_assets.map((a,i)=>{
    const role=a==="rUSDC"?"Declared reserve (not spendable)":a==="ETH"&&w.native_eth_reserved_only?"Gas reserve":[w.bitcoin_token,w.ethereum_token,w.reserve].includes(a)?"Selected":"Observed only";
    const tag=node("span");const dot=node("span",null,"dot");dot.style.backgroundColor=colors[i%colors.length];if(a==="rUSDC"){
      const img=document.createElement("img");img.src="/rusdc.svg";img.alt="";img.width=22;img.height=22;
      tag.append(img,node("span",a));
    }else tag.append(dot,node("span",a));
    const mark=latest?.values_usd[a];
    return [tag,role,w.snapshot?.balances[a]??"—",money(latest?.quotes[a]?.price_usd),money(mark),total>0&&mark!=null?pct(100*Number(mark)/total):"—"];
  }),"No registered assets.");
  assets.append(node("p","Registered inventory only · prices from "+(v.source||"configured source")+" · balance snapshots are unfinalized. Unknown tokens and DeFi positions excluded. rUSDC is a manual USDC-denominated declaration, not a priced or spendable token.","muted small"));
  if(latest?.missing.length)assets.append(node("p","Missing prices: "+latest.missing.join(", ")+" · Priced subtotal: "+money(latest.subtotal_usd),"wallet-warning"));detail.append(assets);
  const lower=node("div",null,"detail-grid wallet-grid"),gasCard=walletPanel("Gas reserve",gas.state),connection=walletPanel("Observation status",w.status.state);
  const gm=node("dl",null,"metrics");if(g){metric(gm,"Native ETH",g.balance_eth);metric(gm,"Planning reserve (ETH)",g.budget_eth);metric(gm,"Shortfall (ETH)",g.shortfall_eth);metric(gm,"Estimated operations",String(g.planning_operations));}metric(gm,"Email alerts",gas.notifications_enabled?"Enabled":"Not configured");gasCard.append(gm,node("p","Planning estimate, not a swap quote.","muted small"));if(gas.status?.error)gasCard.append(node("p",gas.status.error,"wallet-warning"));if(gas.status?.mail_error)gasCard.append(node("p",gas.status.mail_error,"wallet-warning"));
  const cm=node("dl",null,"metrics");metric(cm,"Last wallet block",String(w.snapshot?.block??"—"));metric(cm,"Observed",walletDate(w.snapshot?.timestamp));metric(cm,"RPC provider",w.status.provider||"—");metric(cm,"Strategy connection",advisor.state==="not_configured"?"Not configured":"Shadow only");connection.append(cm);if(w.status.error)connection.append(node("p",w.status.error,"wallet-warning"));for(const attempt of w.status.fallback_attempts||[])connection.append(node("p",attempt.provider+" · "+attempt.reason,"muted small"));lower.append(gasCard,connection);detail.append(lower);
  const movements=walletPanel("Cash-flow reconciliation",v.pending_movements?"pending":null);
  walletTable(movements,["Observed (UTC)","Block","Candidate","Balance changes","Journal matches","Deposit","Withdrawal"],(v.movements||[]).map(m=>{const match=ledger.matches?.[String(m.block)];const hint=match?match.count+" found"+(match.covered?"":" · pending coverage"):"—";const el=node("span",hint);if(match)el.title=match.hashes.join("\n");return [walletDate(m.timestamp),String(m.block),label(m.kind)+(m.source==="finalized_microcredit"?" · finalized microcredit":""),deltaText(m.changes),el,m.reconciled?(m.source==="finalized_microcredit"?m.deposit_usd+" USD":money(m.deposit_usd)):"Unreconciled",m.reconciled?money(m.withdrawal_usd):"—"];}),"No detected balance movements.");
  movements.append(node("p","Net observed changes are not proven external flows; confirm actual deposits and withdrawals in the CLI.","muted small"));detail.append(movements);
  const journal=walletPanel("Finalized transaction journal",ledger.state);
  journal.append(node("p",ledger.count==null?"Transaction journal not initialized or unavailable.":ledger.count+" discovered transactions · scanned through block "+ledger.scanned_through+" · finalized head "+(ledger.status?.finalized??"—"),"muted small"));
  if(ledger.backlog_blocks!=null){
    const progress=node("dl",null,"metrics");
    metric(progress,"Unscanned finalized blocks",String(ledger.backlog_blocks));
    metric(progress,"Journal coverage",pct(ledger.coverage_pct));
    metric(progress,"Last scan range",String(ledger.status?.last_span??"—"));
    metric(progress,"Blocks processed in last run",String(ledger.status?.blocks_this_run??"—"));
    journal.append(progress);
    if(ledger.backlog_blocks>0)journal.append(node("p","Historical catch-up in progress. Entries are incomplete until scanning reaches the finalized head.","wallet-warning"));
    if(ledger.status?.retry_at)journal.append(node("p","RPC retry deferred until "+walletDate(ledger.status.retry_at),"muted small"));
  }
  if(ledger.status?.error)journal.append(node("p",ledger.status.error,"wallet-warning"));
  const controls=node("div",null,"segmented wallet-filters");
  [["all","All"],["exchange_candidate","Exchanges"],["inflow_candidate","In"],["outflow_candidate","Out"]].forEach(([key,name])=>{const button=node("button",name,key===walletFilter?"selected":"");button.type="button";button.setAttribute("aria-pressed",String(key===walletFilter));button.addEventListener("click",()=>{walletFilter=key;renderWallets();});controls.append(button);});journal.append(controls);
  const txs=(ledger.transactions||[]).filter(t=>walletFilter==="all"||t.kind===walletFilter);
  walletTable(journal,["UTC","Transaction","Candidate","Token / native delta","Known fee ETH"],txs.map(t=>{const hash=node("span",t.hash.slice(0,12)+"…"+t.hash.slice(-8),"tx-hash");hash.title=t.hash;const fee=t.known_fee_eth==null?"—":t.known_fee_eth+" ("+label(t.fee_scope)+")";return [walletDate(t.timestamp),hash,label(t.kind),deltaText(t.deltas),fee];}),"No matching finalized registered-token transactions.");
  journal.append(node("p","Registered ERC-20 transfer events only. Native-only transfers, approvals, failed transactions and internal ETH movements may be missing. Exchange classifications are candidates; fees are known receipt components, not guaranteed totals.","muted small"));detail.append(journal);
  walletHistory(v);
}
function applyView(){
  const hash=location.hash||"#overview",wallet=hash==="#wallets",market=hash==="#market";
  $("overview").hidden=wallet||market;$("decisions").hidden=wallet||market;$("wallets").hidden=!wallet;$("market").hidden=!market;
  $("workspace-mode").textContent=wallet?"Self-custody":market?"Market observation":"Paper trading";
  document.querySelectorAll("nav a").forEach(a=>a.classList.toggle("nav-active",a.getAttribute("href")===hash));
  if(data){if(wallet)renderWallets();else if(!market){drawEquity(data.sessions[selected]);drawAllocation(data.sessions[selected]);}}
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
    renderAccounts();renderAccount();renderMarket();renderAudit();renderWatch();renderWallets();applyView();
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
window.addEventListener("hashchange",()=>{applyView();document.getElementById(location.hash.slice(1))?.scrollIntoView();});applyView();
window.addEventListener("resize",()=>{if(data){drawEquity(data.sessions[selected]);drawAllocation(data.sessions[selected]);if(!$("wallets").hidden)walletHistory(data.wallets?.find(w=>w.name===walletSelected)?.valuation);}});
document.addEventListener("visibilitychange",()=>{if(!document.hidden){renderWatch(true);refresh();}});
refresh();setInterval(()=>{if(!document.hidden)refresh();},30000);
