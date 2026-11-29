import test from 'node:test';import assert from 'node:assert/strict';
import {expenseDraft,financeTarget,expenseDecision} from './finance.mjs';
test('drafts cannot submit server-owned status or approval identity',()=>assert.deepEqual(expenseDraft({purpose:'Fieldwork',duty_date:'2026-11-01',department:'4',status:'reimbursed',employee:99}),{purpose:'Fieldwork',duty_date:'2026-11-01',department:4,payment_details:''}));
test('expense targets reject path fragments and unsupported kinds',()=>{assert.equal(financeTarget('expense',12),'12');assert.equal(financeTarget('expense','../12'),null);assert.equal(financeTarget('payroll',12),null)});
test('review sends a chosen delegation and the reason',()=>assert.deepEqual(expenseDecision('returned','Receipt needs clarification','8'),{decision:'returned',note:'Receipt needs clarification',delegation:8}));

test('editing can explicitly clear prior scope without changing create defaults',()=>{const payload=expenseDraft({id:8,purpose:'Updated',duty_date:'2026-11-01',department:'',branch:null,cost_centre:''}); assert.equal(payload.department,null);assert.equal(payload.branch,null);assert.equal(payload.cost_centre,null)});
