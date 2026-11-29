import test from 'node:test';
import assert from 'node:assert/strict';
import { rolesFor, parseNotificationLink, notificationTarget, mapPoint, fitEvidence, evidencePoints, unmapPoint } from './workforce.mjs';

test('explicit organization roles override legacy account role including empty membership',()=>{
 assert.deepEqual(rolesFor({role:'ADMIN',org_roles:[]}),[]);
 assert.deepEqual(rolesFor({role:'EMPLOYEE',org_roles:['HR','DEPARTMENT_MANAGER']}),['HR','DEPARTMENT_MANAGER']);
 assert.deepEqual(rolesFor({role:'HR'}),['HR']);
});
test('notification deep links accept only safe ID/category with no external target',()=>{
 const id='018c7f00-1234-4567-890a-123456789abc';
 assert.deepEqual(parseNotificationLink(`agrieldopayroll://notifications/${id}?category=payroll`),{notification_id:id,category:'payroll'});
 for(const url of [`https://evil/notifications/${id}?category=payroll`,`agrieldopayroll://notifications/../x?category=payroll`,`agrieldopayroll://notifications/${id}?category=unknown`])assert.equal(parseNotificationLink(url),null);
 assert.deepEqual(notificationTarget({target_type:'attendance',target_id:'42'}),{page:'attendance',path:'attendance/shifts/42/'});
 assert.equal(notificationTarget({target_type:'attendance',target_id:'../accounts/'}),null);
});
test('map uses actual evidence and fits both markers without inventing old locations',()=>{
 assert.deepEqual(evidencePoints({check_in_event:null,check_out_event:null}),[]);
 const points=evidencePoints({check_in_event:{latitude:0,longitude:35,accuracy:10},check_out_event:{latitude:0.01,longitude:35.01,accuracy:20}});
 assert.equal(points.length,2);assert.equal(points[0].latitude,0);const fit=fitEvidence(points,320,240);
 for(const point of points){const px=mapPoint(point,fit.zoom);const center=mapPoint(fit,fit.zoom);assert.ok(Math.abs(px.x-center.x)<140);assert.ok(Math.abs(px.y-center.y)<100);}
});

test('panning projection returns the original recorded coordinates',()=>{for(const point of[{latitude:0,longitude:35},{latitude:-1.3,longitude:36.8},{latitude:52,longitude:-179}]){const result=unmapPoint(mapPoint(point,15),15);assert.ok(Math.abs(result.latitude-point.latitude)<0.000001);assert.ok(Math.abs(result.longitude-point.longitude)<0.000001);}});
