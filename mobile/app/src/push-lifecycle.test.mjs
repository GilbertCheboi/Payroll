import test from 'node:test';
import assert from 'node:assert/strict';
import { createPushLifecycle } from './pushLifecycle.mjs';
const deferred=()=>{let resolve;const promise=new Promise(done=>resolve=done);return {promise,resolve};};
function fixture(nativeOverrides={}){
 const calls=[],listeners={},states=[];
 const native={clearActiveScope:async()=>{calls.push('clear');},setActiveScope:async(a,o)=>{calls.push(`scope:${o}:${a}`);},getReadiness:async()=>({configured:true,permission_granted:true,status:'ready'}),getToken:async()=> 'token',deleteToken:async()=>{calls.push('delete-token');},requestPermission:async()=>true,...nativeOverrides};
 const lifecycle=createPushLifecycle({native,subscribe:(event,fn)=>{listeners[event]=fn;return {remove(){delete listeners[event];}};},onState:state=>states.push(state)});
 function session(id){return {accountId:String(id),organizationId:'7',request:async(path,options)=>{calls.push([id,path,options]);return {id:`device-${id}`};},cleanupRequest:async(path,options)=>{calls.push([id,path,options]);return null;}};}
 return {lifecycle,calls,listeners,states,session};
}
test('push setup registers only after permission and stable active scope',async()=>{
 const f=fixture();await f.lifecycle.activate(f.session(42));assert.deepEqual(f.calls.slice(0,2),['clear','scope:7:42']);
 assert.equal(f.calls[2][1],'push-devices/');assert.deepEqual(f.calls[2][2].body,{token:'token',platform:'android'});
 await f.lifecycle.logout();assert.ok(f.calls.includes('delete-token'));assert.ok(f.calls.some(call=>Array.isArray(call)&&call[1]==='push-devices/device-42/'&&call[2].method==='DELETE'));
});
test('token completion after logout is discarded before backend registration',async()=>{
 const held=deferred();const f=fixture({getToken:()=>held.promise});const activating=f.lifecycle.activate(f.session(42));
 while(!f.calls.includes('scope:7:42'))await new Promise(resolve=>setImmediate(resolve));
 const logout=f.lifecycle.logout();held.resolve('late-token');await activating;await logout;
 assert.equal(f.calls.some(call=>Array.isArray(call)&&call[1]==='push-devices/'),false);
});
test('late registration is revoked under old captured session before another account registers',async()=>{
 const held=deferred();const f=fixture();const old=f.session(42);old.request=async()=>held.promise;
 const first=f.lifecycle.activate(old);while(!f.calls.includes('scope:7:42'))await new Promise(resolve=>setImmediate(resolve));
 await new Promise(resolve=>setImmediate(resolve));const next=f.lifecycle.activate(f.session(43));held.resolve({id:'old-device'});await first;await next;
 const cleanup=f.calls.findIndex(call=>Array.isArray(call)&&call[0]===42&&call[1]==='push-devices/old-device/');
 const register=f.calls.findIndex(call=>Array.isArray(call)&&call[0]===43&&call[1]==='push-devices/');assert.ok(cleanup>=0&&register>cleanup);
});
test('denied permission does not register and stale foreground messages are ignored',async()=>{
 const f=fixture({getReadiness:async()=>({configured:true,permission_granted:false,status:'permission_required'})});
 await f.lifecycle.activate(f.session(42));assert.equal(f.calls.some(Array.isArray),false);
 f.lifecycle.suspend();f.listeners.PayrollPushToken?.({token:'old'});await f.lifecycle.idle();assert.equal(f.calls.some(Array.isArray),false);
});
