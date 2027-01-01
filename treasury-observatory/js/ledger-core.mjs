// No SDK or DOM dependency; independently tested logic shared by optional Ledger bundle and dashboard.
export function validateDerivationPath(path){
  if(typeof path!=='string'||!/^m\/44'\/60'\/\d+'(?:\/\d+'?){0,2}$/.test(path))throw Error("Enter an Ethereum derivation path, for example m/44'/60'/0'/0/0.");
  if(path.slice(2).split('/').some(s=>BigInt(s.replace("'",""))>=2147483648n))throw Error('Derivation index out of range.');
  return path;
}
export function verifiedAddress(a){
  if(typeof a!=='string'||!/^0x[0-9a-f]{40}$/i.test(a)||/^0x0{40}$/i.test(a))throw Error('Invalid Ethereum address returned by the Ledger.');
  return a.toLowerCase();
}
export function waitObservable(observable,accept,signal){
  return new Promise((resolve,reject)=>{
    let sub,settled=false;
    const finish=(ok,value)=>{
      if(settled)return;settled=true;signal?.removeEventListener('abort',abort);sub?.unsubscribe();
      ok?resolve(value):reject(value);
    };
    const abort=()=>finish(false,Error('Connection canceled.'));
    if(signal?.aborted){abort();return;}
    signal?.addEventListener('abort',abort,{once:true});
    try{
      sub=observable.subscribe({next:v=>{if(settled)return;try{const r=accept(v);if(r.done)finish(true,r.value);}catch(e){finish(false,e);}},error:e=>finish(false,e),complete:()=>finish(false,Error('Ledger action completed without a result.'))});
      if(settled)sub?.unsubscribe();
    }catch(e){finish(false,e);}
  });
}
