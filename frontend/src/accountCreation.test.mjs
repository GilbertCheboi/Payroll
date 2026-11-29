import test from 'node:test';
import assert from 'node:assert/strict';
import {accountOnlyPayload,emptyAccount} from './accountCreation.mjs';
test('account-only creation sends named account fields and cannot smuggle payroll or authority',()=>{
 assert.deepEqual(accountOnlyPayload({username:' director ',first_name:'  Ada ',last_name:' Member ',email:' ada@example.test ',phone_number:'',password:'Str0ng-Pass!',role:'ADMIN',org_roles:['DIRECTOR'],payroll_profile:{base_salary:999}}),{username:'director',first_name:'Ada',last_name:'Member',email:'ada@example.test',phone_number:null,password:'Str0ng-Pass!',role:'EMPLOYEE'});
});
test('account-only form rejects missing credentials and preserves password whitespace',()=>{
 assert.throws(()=>accountOnlyPayload(emptyAccount()),/username/);
 assert.throws(()=>accountOnlyPayload({username:'name'}),/password/);
 assert.equal(accountOnlyPayload({username:'name',password:' original password '}).password,' original password ');
});
