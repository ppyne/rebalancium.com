export const addr=n=>'0x'+n.toString(16).padStart(40,'0');
export const hash=n=>'0x'+n.toString(16).padStart(64,'0');
const word=v=>BigInt(v).toString(16).padStart(64,'0');
export const cfg={rpcUrl:'http://127.0.0.1:18545',chainId:'31337',observatory:addr(8),refreshSeconds:30,blockTag:'latest'};
export const block={number:'0x16',timestamp:'0x6b36dd05',hash:hash(22)};
export function fixture({status=31,positionStatus=1023,oneShare=1049999}={}){
  const overview=[31337,22,BigInt(block.timestamp),addr(4),addr(5),addr(1),addr(9),addr(9),addr(0),0,1,status,0,0,900000000,900000000,420000000,857142857136054421775n,oneShare,90000000,1000];
  const positions=[
    [addr(6),hash(6),positionStatus,4000,5333,1000000000,360000000,480000000,0,0,1,2n**256n-1n,0,1,400000000,0,1,80000000],
    [addr(7),hash(7),1023,3000,2444,1000000000,270000000,220000000,220000000,220000000,1,2n**256n-1n,0,1,300000000,50000000,0,30000000],
    [addr(10),hash(10),1023,2000,2222,1000000000,180000000,200000000,200000000,200000000,1,2n**256n-1n,0,1,200000000,0,1,0]
  ];
  return '0x'+[...overview,704,positions.length,...positions.flat()].map(word).join('');
}
export function result(method,params){
  if(method==='eth_chainId')return '0x7a69';
  if(method==='eth_getBlockByNumber')return params[0]==='0x0'?{number:'0x0',timestamp:'0x0',hash:hash(0)}:block;
  if(method==='eth_getCode')return '0x6000';
  if(method==='eth_call')return fixture();
  throw Error('Unexpected method '+method);
}
