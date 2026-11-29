import test from 'node:test';
import assert from 'node:assert/strict';
import { attendancePoints, attendanceTarget, reviewPayload } from './attendance.mjs';
test('maps only real location evidence for both events',()=>{
 const points=attendancePoints({check_in_event:{latitude:-1.2,longitude:36.8,accuracy:12},check_out_event:{latitude:null,longitude:null}});
 assert.equal(points.length,1);assert.equal(points[0].kind,'Check-in');
 assert.deepEqual(attendancePoints({check_in_event:null,check_out_event:null}),[]);
});
test('rejects invalid coordinate evidence',()=>assert.deepEqual(attendancePoints({check_in_event:{latitude:100,longitude:12}}),[]));
test('only documented attendance targets create authorized routes',()=>{
 assert.deepEqual(attendanceTarget('attendance','42'),{view:'attendance',type:'shift',id:'42'});
 assert.equal(attendanceTarget('anything','42'),null);
});
test('correction request includes only selected documented fields',()=>{
 assert.deepEqual(reviewPayload({kind:'correction',action:'in',site:'3',proposed_at:'2026-01-01T09:00',reason:'Missing scan'},'uuid'),{kind:'correction',action:'in',site:3,proposed_at:new Date('2026-01-01T09:00').toISOString(),reason:'Missing scan',request_id:'uuid'});
});
