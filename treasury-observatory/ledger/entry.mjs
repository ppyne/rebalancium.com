// Hardware address verification and gated local Anvil research signing.
import {DeviceManagementKitBuilder,DeviceActionStatus} from '@ledgerhq/device-management-kit';
import {webHidTransportFactory} from '@ledgerhq/device-transport-kit-web-hid';
import {SignerEthBuilder} from '@ledgerhq/device-signer-kit-ethereum';
import {validateDerivationPath,verifiedAddress,waitObservable} from '../js/ledger-core.mjs';

export async function readLedgerAddress(path,{signal,onStatus=()=>{}}={}){
  validateDerivationPath(path);
  if(!globalThis.isSecureContext||!navigator.hid)throw Error('Ledger USB requires a secure context and WebHID-enabled browser.');
  if(signal?.aborted)throw Error('Connection canceled.');
  const dmk=new DeviceManagementKitBuilder().addTransport(webHidTransportFactory).build();
  let sessionId,action;
  try{
    onStatus('Select your Ledger in the browser device picker.');
    // No await before startDiscovering: WebHID requires the initiating user gesture.
    const device=await waitObservable(dmk.startDiscovering({}),x=>({done:true,value:x}),signal);
    await dmk.stopDiscovering();
    if(signal?.aborted)throw Error('Connection canceled.');
    onStatus('Connecting. Unlock Ledger and open its Ethereum app.');
    sessionId=await dmk.connect({device});
    if(signal?.aborted)throw Error('Connection canceled.');
    const signer=new SignerEthBuilder({dmk,sessionId}).build();
    // Do not request chain code, dynamic network context, signatures or secrets.
    action=signer.getAddress(path.slice(2),{checkOnDevice:true,returnChainCode:false});
    onStatus('Verify the displayed Ethereum address on your Ledger.');
    const output=await waitObservable(action.observable,state=>{
      if(state.status===DeviceActionStatus.Completed)return {done:true,value:state.output};
      if(state.status===DeviceActionStatus.Error)throw Error('Ledger rejected or could not complete address verification.');
      if(state.status===DeviceActionStatus.Stopped)throw Error('Ledger address verification stopped.');
      if(state.status===DeviceActionStatus.Pending)onStatus('Unlock Ledger, open Ethereum and confirm the displayed address on the device.');
      return {done:false};
    },signal);
    return verifiedAddress(output?.address);
  }finally{
    try{if(signal?.aborted)action?.cancel();}catch{}
    try{await dmk.stopDiscovering();}catch{}
    try{if(sessionId)await dmk.disconnect({sessionId});}catch{}
    try{dmk.close();}catch{}
  }
}

// Local-only test execution. Does not broadcast or expose arbitrary signing.
import {unsignedBytes,attachSignature,verifySigned} from './tx-codec.mjs';
export {verifySigned};
export async function signLocalLedger(path,plan,{signal,onStatus=()=>{}}={}){
  validateDerivationPath(path);
  if(!globalThis.isSecureContext||!navigator.hid||!/^http:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?$/.test(location.origin))throw Error('Local WebHID test origin required.');
  if(signal?.aborted)throw Error('Connection canceled.');
  const bytes=unsignedBytes(plan);
  const dmk=new DeviceManagementKitBuilder().addTransport(webHidTransportFactory).build();
  let sessionId,action;
  try{
    onStatus('Select Ledger. Reject if the device cannot clearly display the reviewed operation.');
    const device=await waitObservable(dmk.startDiscovering({}),x=>({done:true,value:x}),signal);
    await dmk.stopDiscovering();
    if(signal?.aborted)throw Error('Connection canceled.');
    sessionId=await dmk.connect({device});
    if(signal?.aborted)throw Error('Connection canceled.');
    const signer=new SignerEthBuilder({dmk,sessionId}).build();
    action=signer.signTransaction(path.slice(2),bytes);
    onStatus('Review the exact operation on Ledger. Reject unknown or blind signing.');
    const signature=await waitObservable(action.observable,state=>{
      if(state.status===DeviceActionStatus.Completed)return {done:true,value:state.output};
      if(state.status===DeviceActionStatus.Error||state.status===DeviceActionStatus.Stopped)throw Error('Ledger rejected or could not complete signing.');
      if(state.status===DeviceActionStatus.Pending)onStatus('Review Ledger screen; reject if destination, method or amounts are not clear. Do not enable blind signing.');
      return {done:false};
    },signal);
    return attachSignature(plan,signature);
  }finally{
    try{if(signal?.aborted)action?.cancel();}catch{}
    try{await dmk.stopDiscovering();}catch{}
    try{if(sessionId)await dmk.disconnect({sessionId});}catch{}
    try{dmk.close();}catch{}
  }
}
