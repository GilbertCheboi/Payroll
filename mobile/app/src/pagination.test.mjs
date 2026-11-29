import test from 'node:test';
import assert from 'node:assert/strict';
import { fetchAllPages } from './pagination.mjs';
test('department selection includes every page and preserves query filters', async()=> {
 const calls=[];
 const result=await fetchAllPages(async path=>{
  calls.push(path);
  return calls.length===1 ? {results:[{id:1}],next:'https://payroll.example/api/departments/?status=active&page=2'}
   : {results:[{id:2}],next:null};
 },'departments/?status=active');
 assert.deepEqual(result,[{id:1},{id:2}]);
 assert.equal(calls[1],'departments/?status=active&page=2');
});
