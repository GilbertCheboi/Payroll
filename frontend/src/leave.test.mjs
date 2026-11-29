import test from 'node:test';import assert from 'node:assert/strict';
import { leaveSubmission, leaveTarget } from './leave.mjs';
test('planned submission includes selected profile and no exception reason',()=>assert.deepEqual(leaveSubmission({leave_type:'ANNUAL',start_date:'2027-03-10',end_date:'2027-03-12',reason:'Travel',notice_category:'planned',relief_employee:'24',handover_notes:'Tasks',notice_exception_reason:'stale'}),{leave_type:'ANNUAL',start_date:'2027-03-10',end_date:'2027-03-12',reason:'Travel',notice_category:'planned',relief_employee:24,handover_notes:'Tasks'}));
test('only numeric leave target accepted',()=>{assert.equal(leaveTarget('leave','12'),'12');assert.equal(leaveTarget('leave','../12'),null)});

test('cancellation carries an explicit reason without writable request identity',async()=>{
 const {leaveAction}=await import('./leave.mjs');
 assert.deepEqual(leaveAction('cancel',{reason:'Department changed',employee_profile:999}),{endpoint:'cancel',payload:{reason:'Department changed'}});
});
test('delegated approval carries only the chosen delegation and review note',async()=>{
 const {leaveAction}=await import('./leave.mjs');
 assert.deepEqual(leaveAction('approve',{reason:'Coverage reviewed',delegation:'18'}),{endpoint:'approve',payload:{reason:'Coverage reviewed',delegation:18}});
});
