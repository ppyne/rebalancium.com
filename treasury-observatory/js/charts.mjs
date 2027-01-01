export function drawChart(canvas,rows,series='share'){
  const dpr=window.devicePixelRatio||1,w=Math.max(280,canvas.clientWidth),h=210;
  canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);
  const c=canvas.getContext('2d');c.scale(dpr,dpr);c.font='11px system-ui';c.fillStyle='#99a9bd';
  const values=rows.map(s=>{
    let raw=null;
    if(series==='share'&&BigInt(s.overview.totalShares)>0n)raw=s.overview.oneShareValue;
    if(series==='nav')raw=s.overview.vaultNAV;
    if(series==='liquid')raw=s.overview.availableLiquidity;
    if(series.startsWith('pnl:')){
      const p=s.positions.find(p=>p.adapter===series.slice(4));
      if(p&&p.pnlMagnitude!==null&&p.pnlNonnegative!==null)raw=BigInt(p.pnlMagnitude)*(p.pnlNonnegative?1n:-1n);
    }
    return {t:Number(s.overview.timestamp),v:raw===null?null:Number(raw)/1e6};
  });
  const good=values.filter(p=>p.v!==null&&Number.isFinite(p.v));
  if(good.length<2){c.textAlign='center';c.fillText('Collect more observations to display performance.',w/2,h/2);return;}
  const min=Math.min(...good.map(p=>p.v)),max=Math.max(...good.map(p=>p.v)),span=max-min||Math.max(Math.abs(min)*.001,.000001),lo=min-(max===min?span/2:span*.1),hi=max+(max===min?span/2:span*.1);
  const left=64,right=w-12,top=12,bottom=h-28,t0=values[0].t,t1=values.at(-1).t,x=t=>left+(t-t0)/(t1-t0||1)*(right-left),y=v=>bottom-(v-lo)/(hi-lo)*(bottom-top);
  c.textAlign='right';for(let i=0;i<5;i++){const value=lo+(hi-lo)*i/4,yy=y(value);c.strokeStyle='#25354a';c.beginPath();c.moveTo(left,yy);c.lineTo(right,yy);c.stroke();c.fillText(value.toFixed(series==='share'?6:2),left-7,yy+4);}
  c.strokeStyle='#51dbbd';c.lineWidth=2;c.beginPath();let started=false;for(const p of values){if(p.v===null||!Number.isFinite(p.v)){started=false;continue;}if(!started){c.moveTo(x(p.t),y(p.v));started=true;}else c.lineTo(x(p.t),y(p.v));}c.stroke();
  c.textAlign='left';c.fillText(new Date(t0*1000).toLocaleDateString(),left,h-6);c.textAlign='right';c.fillText(new Date(t1*1000).toLocaleDateString(),right,h-6);
}
