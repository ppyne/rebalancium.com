import {collectionKey} from './rpc.mjs';
let dbPromise;
function open(){
  if(!dbPromise)dbPromise=new Promise((resolve,reject)=>{
    const r=indexedDB.open('rebalancium-treasury-observatory',1);
    r.onupgradeneeded=()=>{const store=r.result.createObjectStore('snapshots',{keyPath:['collection','number']});store.createIndex('collection','collection');};
    r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);r.onblocked=()=>reject(Error('History database blocked'));
  });
  return dbPromise;
}
function request(tx,r){return new Promise((resolve,reject)=>{let value;r.onsuccess=()=>{value=r.result;};r.onerror=()=>reject(r.error);tx.oncomplete=()=>resolve(value);tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error||Error('History transaction aborted'));});}
const number=s=>BigInt(s.overview.blockNumber).toString().padStart(78,'0');
export async function save(s){
  const db=await open(),tx=db.transaction('snapshots','readwrite');
  return request(tx,tx.objectStore('snapshots').put({collection:collectionKey(s),number:number(s),snapshot:s}));
}
export async function list(s){
  const db=await open(),tx=db.transaction('snapshots','readonly');
  const rows=await request(tx,tx.objectStore('snapshots').index('collection').getAll(collectionKey(s)));
  return rows.sort((a,b)=>a.number.localeCompare(b.number)).map(r=>r.snapshot);
}
export async function clear(s){
  const db=await open(),tx=db.transaction('snapshots','readwrite'),store=tx.objectStore('snapshots');
  await new Promise((resolve,reject)=>{
    const r=store.index('collection').openKeyCursor(collectionKey(s));
    r.onsuccess=()=>{const cursor=r.result;if(cursor){store.delete(cursor.primaryKey);cursor.continue();}};
    tx.oncomplete=resolve;tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error);
  });
}
