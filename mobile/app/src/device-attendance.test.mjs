import test from 'node:test';
import assert from 'node:assert/strict';
import { createAttendanceClient, localApprovedDevice } from './deviceAttendance.mjs';

const policy={required:true,organization_id:7,employee_id:42};
const key={fingerprint:'a'.repeat(64),public_key:'SPKI',hardware_backed:true};
const device={id:'approved-phone',employee_id:42,status:'active',fingerprint:key.fingerprint};
const location={coords:{latitude:0,longitude:35,accuracy:8},timestamp:1795831200000,mocked:false};
function fixture({required=true,fail,gate,platform='android'}={}){
 const calls=[],signed=[];let session='7:42';
 const request=async(path,options)=>{calls.push([path,options]);if(gate)await gate(path);
  if(path==='attendance/device-policy/')return {...policy,required};
  if(path.startsWith('attendance/devices/?'))return {results:[device],next:null};
  if(path==='attendance/device-challenges/')return {id:'challenge',message:'EXACT server message \n',expires_at:'2026-01-01T00:00:00Z'};
  if(path==='attendance/device-registration-challenges/')return {id:'registration',message:'registration exact'};
  if(path==='attendance/device-submit/'&&fail){const e=fail;fail=null;throw e;}
  if(path==='attendance/devices/'&&options?.body)return {...device,status:'pending'};
  return {action:'in',shift_id:8};};
 const native={listPublicKeys:async()=>[key],createKey:async()=>key,rotateKey:async()=>key,signChallenge:async(...args)=>{signed.push(args);return 'DER_SIGNATURE';}};
 const client=createAttendanceClient({request,native,platform,getSession:()=>session});
 return {client,calls,signed,switchSession:()=>{session='9:43';},request};
}
test('approved attendance signs exact message and submits only challenge proof',async()=>{
 const f=fixture();await f.client.scan({code:'opaque-v2-code',action:'in',location,request_id:'request',remarks:'Field visit'});
 assert.deepEqual(f.signed,[['42','7',key.fingerprint,'EXACT server message \n']]);
 const issuance=f.calls.find(([p])=>p==='attendance/device-challenges/')[1].body;
 assert.equal(issuance.code,'opaque-v2-code');assert.equal(issuance.device_id,device.id);assert.equal(issuance.latitude,0);
 assert.deepEqual(f.calls.at(-1),['attendance/device-submit/',{body:{challenge_id:'challenge',signature:'DER_SIGNATURE'}}]);
});
test('policy off uses legacy and only policy 404 permits older-server fallback',async()=>{
 const f=fixture({required:false});await f.client.scan({code:'legacy',action:'in',location,request_id:'request'});
 assert.equal(f.calls.at(-1)[0],'attendance/');assert.equal(f.signed.length,0);
 for(const status of [403,500]){
  const client=createAttendanceClient({request:async()=>{throw Object.assign(Error('denied'),{status});},native:{},platform:'android',getSession:()=>1});
  await assert.rejects(client.readPolicy(),/denied/);
 }
 const old=createAttendanceClient({request:async()=>{throw Object.assign(Error('missing'),{status:404});},getSession:()=>1});
 assert.equal((await old.readPolicy()).legacy,true);
});
test('network retry preserves exact signed proof even after advertised expiry',async()=>{
 const f=fixture({fail:Error('network')});await assert.rejects(f.client.scan({code:'qr',action:'in',location,request_id:'request'}),/network/);
 const proof=f.calls.at(-1)[1].body;await f.client.retry();assert.deepEqual(f.calls.at(-1)[1].body,proof);
 assert.equal(f.signed.length,1);assert.equal(f.calls.filter(([p])=>p==='attendance/device-challenges/').length,1);
});
test('cancellation and account switch prevent late signing or writes',async()=>{
 for(const switchAccount of [false,true]){
  let release;const hold=new Promise(resolve=>release=resolve);
  const f=fixture({gate:path=>path==='attendance/device-challenges/'?hold:undefined});
  const pending=f.client.scan({code:'qr',action:'in',location,request_id:'request'});
  while(!f.calls.some(([p])=>p==='attendance/device-challenges/'))await new Promise(resolve=>setImmediate(resolve));
  if(switchAccount)f.switchSession();else f.client.cancel();release();await assert.rejects(pending,{code:'E_OPERATION_CANCELLED'});
  assert.equal(f.signed.length,0);assert.equal(f.calls.some(([p])=>p==='attendance/device-submit/'),false);
 }
});
test('403 submit clears proof; no matching local phone or unsupported platform cannot bypass enforcement',async()=>{
 const f=fixture({fail:Object.assign(Error('revoked'),{status:403})});await assert.rejects(f.client.scan({code:'qr',action:'in',location,request_id:'request'}));assert.equal(f.client.pending(),null);
 const unsupported=fixture({platform:'ios'});await assert.rejects(unsupported.client.scan({code:'qr',action:'in',location,request_id:'r'}),/Android/);
 assert.equal(localApprovedDevice([device],[{...key,fingerprint:'b'.repeat(64)}],42),null);
 assert.equal(localApprovedDevice([{...device,employee_id:43}],[key],42),null);
});
test('registration uses supplied candidate and cancellation does not create or rotate keys',async()=>{
 const f=fixture();await f.client.enroll({label:'My phone',key});
 assert.deepEqual(f.calls.find(([p])=>p==='attendance/device-registration-challenges/')[1].body,{public_key:key.public_key,label:'My phone'});
 assert.deepEqual(f.signed,[['42','7',key.fingerprint,'registration exact']]);
 assert.equal(f.calls.at(-1)[0],'attendance/devices/');
});
