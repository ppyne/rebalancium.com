import {Transaction,Signature, getBytes} from 'ethers';
import {verifiedAddress} from '../js/ledger-core.mjs';
function transaction(plan){
  const who=verifiedAddress(plan.who),to=verifiedAddress(plan.to);
  if(String(plan.chainId)!=='31337'||!Number.isSafeInteger(plan.nonce)||plan.nonce<0||!/^0x[0-9a-f]+$/i.test(plan.data))throw Error('Invalid local transaction plan.');
  const vault=verifiedAddress(plan.vault),asset=verifiedAddress(plan.asset);
  const selector={approve:'0x095ea7b3',revoke:'0x095ea7b3',deposit:'0xf232f264',redeem:'0xb6c37bb2'}[plan.kind];
  const word=n=>BigInt(n).toString(16).padStart(64,'0');
  if(!selector)throw Error('Unsupported transaction kind.');
  const approval=plan.kind==='approve'||plan.kind==='revoke';
  const expected=approval?selector+vault.slice(2).padStart(64,'0')+word(plan.amount):selector+word(plan.amount)+word(plan.minimum)+word(plan.deadline);
  if(to!==(approval?asset:vault)||plan.data.toLowerCase()!==expected||BigInt(plan.amount)<0n||(!approval&&BigInt(plan.minimum)<=0n)||(plan.kind==='revoke'&&BigInt(plan.amount)!==0n)||(plan.kind==='approve'&&BigInt(plan.amount)<=0n))throw Error('Plan calldata differs from reviewed operation.');
  const gasLimit=BigInt(plan.gasLimit),maxFeePerGas=BigInt(plan.gasPrice);
  if(gasLimit<=0n||gasLimit>10000000n||maxFeePerGas<=0n)throw Error('Invalid local gas limits.');
  return Transaction.from({type:2,chainId:31337n,nonce:plan.nonce,to,value:0n,data:expected,gasLimit,maxFeePerGas,maxPriorityFeePerGas:0n,accessList:[]});
}
export function unsignedBytes(plan){return getBytes(transaction(plan).unsignedSerialized);}
export function attachSignature(plan,signature){
  const tx=transaction(plan);
  tx.signature=Signature.from({r:signature.r,s:signature.s,v:signature.v});
  const raw=tx.serialized;verifySigned(plan,raw);return raw;
}
export function verifySigned(plan,raw){
  const expected=transaction(plan),tx=Transaction.from(raw);
  if(!tx.isSigned()||tx.unsignedSerialized!==expected.unsignedSerialized||tx.from?.toLowerCase()!==verifiedAddress(plan.who))throw Error('Signed transaction differs from reviewed plan or Ledger account.');
  return tx.hash;
}
