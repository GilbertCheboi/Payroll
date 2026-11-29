import test from 'node:test';
import assert from 'node:assert/strict';
import { rolesForProfile, navigationForRoles, fetchAll } from './workforce.mjs';
test('explicit empty organization roles override legacy administrator', () => {
  assert.deepEqual(rolesForProfile({role:'ADMIN', org_roles:[]}), []);
  assert.equal(navigationForRoles([]).some(x => x.key === 'organization-admin'), false);
});
test('director has workforce access without payroll management', () => {
  const keys = navigationForRoles(['DIRECTOR']).map(x => x.key);
  assert.ok(keys.includes('notifications'));
  assert.ok(!keys.includes('payroll'));
});
test('pagination follows next and includes every page', async () => {
  const api = {get: async url => ({data: url === 'items/' ? {results:[1],next:'items/?page=2'} : {results:[2],next:null}})};
  assert.deepEqual(await fetchAll(api, 'items/'), [1,2]);
});

test('pagination rejects a link to another origin before sending credentials', async () => {
  let calls=0;
  const api={defaults:{baseURL:'/api/'},get:async()=>{calls++;return {data:{results:[],next:'https://attacker.example/api/items/'}}}};
  await assert.rejects(fetchAll(api,'items/'), /Invalid pagination link/);
  assert.equal(calls,1);
});
test('pagination propagates server errors', async () => {
  const api={get:async()=>{throw new Error('forbidden')}};
  await assert.rejects(fetchAll(api,'items/'), /forbidden/);
});
