import test from 'node:test';
import assert from 'node:assert/strict';
import { createApi } from './api.mjs';
test('missing deployed endpoints explain the update needed', async () => {
  const api=createApi('https://payroll.example/api/', async () => ({ok:false,status:404,json:async()=>{throw new Error('HTML')}}));
  await assert.rejects(api.request('work-sites/'), /server.*update/i);
});
test('validation errors retain their field names', async () => {
  const api=createApi('https://payroll.example/api/',async()=>({ok:false,status:400,json:async()=>({payroll_profile:{department:['Choose a department.']}})}));
  await assert.rejects(api.request('employees/',{body:{}}), /department: Choose a department/);
});

test('a late successful response cannot cross a changed account session', async () => {
 let finish;const api=createApi('https://payroll.example/api/',()=>new Promise(resolve=>finish=resolve));
 const pending=api.request('accounts/me/');api.restore('next');finish(new Response(JSON.stringify({id:42}),{status:200}));
 await assert.rejects(pending,/Session changed/);
});
test('captured cleanup requests keep their original account and organization', async () => {
 const calls=[];const api=createApi('https://payroll.example/api/',async(url,options)=>{calls.push([url,options]);return new Response(JSON.stringify(url.endsWith('token/')?{access:'old-access',refresh:'old-refresh'}:{}),{status:200});});
 await api.signIn('old','password');const cleanup=api.captureRequest(7);api.restore('new-refresh');
 await cleanup('push-devices/id/',{method:'DELETE'});assert.equal(calls.at(-1)[1].headers.Authorization,'Bearer old-access');assert.equal(calls.at(-1)[1].headers['X-Organization-ID'],'7');
});

test('private document downloads accept validated file types and reject HTML responses', async () => {
  for (const contentType of ['application/pdf', 'image/jpeg', 'image/png']) {
    const api = createApi('https://payroll.example/api/', async () => new Response('file bytes', { headers: { 'Content-Type': contentType } }));
    assert.equal((await api.request('expenses/4/documents/9/', { document: true })).headers.get('Content-Type'), contentType);
  }
  const api = createApi('https://payroll.example/api/', async () => new Response('<html>login</html>', { headers: { 'Content-Type': 'text/html' } }));
  await assert.rejects(api.request('expenses/4/documents/9/', { document: true }), /requested document/);
});
