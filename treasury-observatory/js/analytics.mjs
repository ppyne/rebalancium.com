export const bn=v=>v===null||v===undefined?null:BigInt(v);
export function formatUnits(v,decimals=6,places=2){
  if(v===null||v===undefined)return '—';
  let n=BigInt(v), sign=n<0n?'−':''; if(n<0n)n=-n;
  const scale=10n**BigInt(decimals), whole=n/scale;
  const fraction=(n%scale).toString().padStart(decimals,'0').slice(0,places);
  return sign+whole.toLocaleString('en-US')+(places&&decimals?'.'+fraction:'');
}
export const pct=v=>v===null||v===undefined?'—':formatUnits(v,2,2)+'%';
export const pnl=p=>p.pnlMagnitude===null||p.pnlNonnegative===null?null:BigInt(p.pnlMagnitude)*(p.pnlNonnegative?1n:-1n);
export function reconcile(s){
  const o=s.overview,p=s.positions, alerts=[];
  if(o.vaultNAV===null||o.managerNAV===null)alerts.push('NAV unavailable — do not interpret missing values as zero.');
  else if(p.every(x=>x.nav!==null)){
    const managed=BigInt(o.managerIdle)+p.reduce((n,x)=>n+BigInt(x.nav),0n);
    if(managed!==BigInt(o.managerNAV)||managed+BigInt(o.vaultIdle)!==BigInt(o.vaultNAV))alerts.push('NAV reconciliation mismatch.');
  }
  if(o.availableLiquidity===null)alerts.push('Liquidity unavailable.');
  else if(p.every(x=>x.automaticLiquidity!==null)){
    const liq=BigInt(o.vaultIdle)+BigInt(o.managerIdle)+p.reduce((n,x)=>n+BigInt(x.automaticLiquidity),0n);
    if(liq!==BigInt(o.availableLiquidity))alerts.push('Liquidity reconciliation mismatch.');
  }
  if(o.idleTarget!==null&&BigInt(o.managerIdle)<BigInt(o.idleTarget))alerts.push('Manager cash below its configured idle target.');
  if(o.paused)alerts.push('Vault is paused.');
  for(const x of p)if(x.nav!==null&&x.liquid!==null&&BigInt(x.nav)>0n&&BigInt(x.liquid)===0n)alerts.push('Position has NAV but no quoted exit liquidity: '+x.adapter);
  if(o.status!=='31'||p.some(x=>x.status!=='1023'))alerts.push('One or more observation fields are unavailable.');
  return alerts;
}
export function performance(rows){
  const valid=rows.filter(s=>s.overview.oneShareValue!==null&&BigInt(s.overview.oneShareValue)>0n&&BigInt(s.overview.totalShares)>0n);
  if(valid.length<2)return null;
  const a=valid[0].overview,b=valid.at(-1).overview;
  const seconds=Number(BigInt(b.timestamp)-BigInt(a.timestamp));
  if(seconds<=0)return null;
  // Quotations are already rounded to raw USDC; conversion to Number is for visualization only.
  const ratio=Number(BigInt(b.oneShareValue)*1000000000000n/BigInt(a.oneShareValue))/1e12;
  const annual=seconds>=7*86400?Math.expm1(Math.log(ratio)*31536000/seconds):null;
  return {seconds,period:ratio-1,annual:Number.isFinite(annual)?annual:null,from:a.blockNumber,to:b.blockNumber};
}
