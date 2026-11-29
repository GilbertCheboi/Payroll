import test from 'node:test';
import assert from 'node:assert/strict';
import { prepareLeave, noticeCalendarDays, leaveDecision } from './leaveWorkflow.mjs';
const form={leave_type:'ANNUAL',start_date:'2026-12-10',end_date:'2026-12-12',reason:'Family commitment',relief_employee:'24',handover_notes:'Pending duties',notice_category:'planned'};
test('planned leave respects authoritative calendar notice including configured zero',()=>{
 assert.equal(noticeCalendarDays('2026-12-10','2026-12-03'),7);
 assert.equal(prepareLeave(form,{today:'2026-12-03',planned_leave_notice_days:7}).relief_employee,24);
 assert.throws(()=>prepareLeave(form,{today:'2026-12-04',planned_leave_notice_days:7}),/7 calendar days/);
 assert.doesNotThrow(()=>prepareLeave({...form,start_date:'2026-12-03'},{today:'2026-12-03',planned_leave_notice_days:0}));
});
test('exceptions require justification and planned requests require a real relief nominee',()=>{
 assert.throws(()=>prepareLeave({...form,relief_employee:''},{}),/relief/);
 assert.throws(()=>prepareLeave({...form,notice_category:'urgent',notice_exception_reason:''},{}),/justification/);
 assert.equal(prepareLeave({...form,notice_category:'urgent',notice_exception_reason:'Urgent family need',relief_employee:''},{}).notice_exception_reason,'Urgent family need');
 assert.throws(()=>prepareLeave({...form,start_date:'2026-02-30'},{}),/date/);
});
test('review actions follow server hints and never allow a completed request mutation',()=>{
 const row={id:8,status:'PENDING',available_actions:['approve','reject','accept_handover']};
 assert.deepEqual(leaveDecision(row,'approve','Coverage checked','12'),{path:'leaves/8/approve/',body:{reason:'Coverage checked',delegation:12}});
 assert.throws(()=>leaveDecision(row,'reject',''),/reason/);
 assert.throws(()=>leaveDecision({...row,status:'CANCELLED'},'approve','x'),/available/);
 assert.throws(()=>leaveDecision(row,'waive_handover','x'),/available/);
});
