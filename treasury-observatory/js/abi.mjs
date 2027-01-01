// Fixed ABI of TreasuryObservatory.observe() in contracts 0.44.0.
export const SELECTOR = '0x14fc78fc';
const overviewFields = 'chainId blockNumber timestamp vaultAddress:a managerAddress:a underlying:a governance:a executor:a guardian:a paused:b configurationNonce status vaultIdle managerIdle managerNAV vaultNAV availableLiquidity totalShares oneShareValue idleTarget idleWeightBps'.split(' ');
const positionFields = 'adapter:a liquidityGroup:h status targetWeightBps currentWeightBps cap targetAssets nav liquid automaticLiquidity minimumDeposit maxDeposit externalUnits hasPosition:b supplied recalled pnlNonnegative:b pnlMagnitude'.split(' ');
const overviewFlags = {managerNAV:1,idleTarget:1,vaultNAV:2,availableLiquidity:4,oneShareValue:8};
const positionFlags = {nav:1,liquid:2,maxDeposit:4,minimumDeposit:8,liquidityGroup:16,externalUnits:32,hasPosition:64,pnlNonnegative:128,pnlMagnitude:128,targetAssets:256,currentWeightBps:512};
function tuple(words, fields) {
  return Object.fromEntries(fields.map((f,i)=>{
    const [name,type] = f.split(':'), w=words[i], n=BigInt('0x'+w);
    if(type==='a'){if(n>>160n)throw Error('Noncanonical address');return [name,'0x'+w.slice(-40).toLowerCase()];}
    if(type==='h')return [name,'0x'+w.toLowerCase()];
    if(type==='b'){if(n!==0n&&n!==1n)throw Error('Noncanonical boolean');return [name,n===1n];}
    return [name,n.toString()];
  }));
}
function mask(obj,flags){for(const [field,bit] of Object.entries(flags))if(!(BigInt(obj.status)&BigInt(bit)))obj[field]=null;}
export function decodeObserve(raw){
  if(typeof raw!=='string'||raw.length>2000000||!/^0x(?:[a-fA-F0-9]{64})+$/.test(raw))throw Error('Invalid observe() response');
  const words=raw.slice(2).match(/.{64}/g), n=overviewFields.length,m=positionFields.length;
  if(words.length<n+2||BigInt('0x'+words[n])!==BigInt(32*(n+1)))throw Error('Invalid ABI offset');
  const len=BigInt('0x'+words[n+1]);
  if(len>256n||BigInt(words.length)!==BigInt(n+2)+len*BigInt(m))throw Error('Invalid ABI length');
  const overview=tuple(words.slice(0,n),overviewFields);mask(overview,overviewFlags);
  const positions=Array.from({length:Number(len)},(_,i)=>{
    const p=tuple(words.slice(n+2+i*m,n+2+(i+1)*m),positionFields);
    mask(p,positionFlags);if(!(BigInt(overview.status)&16n))p.automaticLiquidity=null;return p;
  });
  return {overview,positions};
}
