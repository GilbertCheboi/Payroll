import test from 'node:test';import assert from 'node:assert/strict';
import {createWebPushLifecycle} from './webPushLifecycle.mjs';
const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve}};
function fixture(request){let session={key:'A',request};const enabled=[],saved=[];const platform={obtain:async()=>'token',setEnabled:async value=>enabled.push(value),subscribe:()=>()=>{},deleteToken:async()=>{}};return {platform,enabled,saved,set:value=>{session=value},controller:createWebPushLifecycle({capture:()=>session,platform,onRegistered:id=>saved.push(id)})}}
test('logout during backend registration revokes with original session and cannot re-enable delivery',async()=>{
 const gate=deferred(),calls=[];const f=fixture(async(path,options)=>{calls.push([path,options.method]);return options.method==='POST'?gate.promise:{}});
 const enabling=f.controller.enable({},()=>{});await new Promise(r=>setTimeout(r,0));const logout=f.controller.logout();f.set(null);gate.resolve({id:'old-device'});await Promise.all([enabling,logout]);
 assert.deepEqual(calls,[['push-devices/','POST'],['push-devices/old-device/','DELETE']]);assert.ok(!f.enabled.includes(true));assert.deepEqual(f.saved,[null]);
});
test('account change while SDK token is pending prevents backend registration',async()=>{
 let calls=0;const gate=deferred();const f=fixture(async()=>{calls++;return{id:'device'}});f.platform.obtain=()=>gate.promise;
 const pending=f.controller.enable({});await new Promise(r=>setTimeout(r,0));f.set({key:'B',request:async()=>({})});gate.resolve('token');await pending;assert.equal(calls,0);
});
test('active registration enables generic delivery and logout disables it',async()=>{
 const f=fixture(async()=>({id:'device'}));await f.controller.enable({});await f.controller.logout();assert.deepEqual(f.enabled,[true,false]);assert.deepEqual(f.saved,['device',null]);
});
