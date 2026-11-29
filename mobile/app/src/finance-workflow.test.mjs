import test from 'node:test';
import assert from 'node:assert/strict';
import { reimbursementPayload, expenseReview, approvalTarget, explicitAllocation } from './financeWorkflow.mjs';
const claim={id:4,workflow_kind:'staged',status:'approved',total:'125.50',approved_amount:'125.50',duty_date:'2026-11-01',available_actions:['reimburse']};
test('staged reimbursement requires exact approved amount, reference and matching payment proof',()=>{
 const form={amount:'125.50',method:'bank',paid_on:'2026-11-20',reference:'BANK-001',proof:'9',remarks:'Payment confirmed'};
 assert.deepEqual(reimbursementPayload(claim,form,[{id:9,kind:'payment'}]),{amount:'125.50',method:'bank',paid_on:'2026-11-20',reference:'BANK-001',proof:9,remarks:'Payment confirmed'});
 assert.throws(()=>reimbursementPayload(claim,{...form,amount:'125.49'},[{id:9,kind:'payment'}]),/exact/);
 assert.throws(()=>reimbursementPayload(claim,{...form,reference:''},[{id:9,kind:'payment'}]),/reference/);
 assert.throws(()=>reimbursementPayload(claim,form,[{id:9,kind:'supporting'}]),/proof/);
});
test('current-stage expense actions and delegation IDs are explicit',()=>{
 assert.deepEqual(expenseReview({id:4,available_actions:['approve']},'approved','Checked','12'),{decision:'approved',note:'Checked',delegation:12});
 assert.throws(()=>expenseReview({available_actions:[]},'approved','x'),/available/);
 assert.throws(()=>expenseReview({available_actions:['return']},'returned',''),/reason/);
});
test('approval centre source routing rejects arbitrary URLs and validates record identities',()=>{
 assert.deepEqual(approvalTarget({kind:'expense',id:4,url:'/api/expenses/4/'}),{page:'expenses',path:'expenses/4/'});
 assert.equal(approvalTarget({kind:'expense',id:4,url:'https://evil/expenses/4/'}),null);
 assert.equal(approvalTarget({kind:'leave',id:'../x',url:'/api/leaves/../x/'}),null);
 assert.deepEqual(explicitAllocation({employee:'7',leave_type:'ANNUAL',year:'2027',days:'0',reason:'No allocation'}),{employee_profile:7,leave_type:'ANNUAL',year:2027,days:0,reason:'No allocation'});
});

test('optional legacy reimbursement proof is retained and must be a payment document from the claim',()=>{
 const legacy={...claim,workflow_kind:'legacy'},form={amount:'125.50',method:'cash',paid_on:'2026-11-20',reference:'',proof:'9'};
 assert.equal(reimbursementPayload(legacy,form,[{id:9,kind:'payment',claim:4}]).proof,9);
 assert.equal('proof' in reimbursementPayload(legacy,{...form,proof:''},[]),false);
 assert.throws(()=>reimbursementPayload(legacy,form,[{id:9,kind:'supporting'}]),/proof/);
 assert.throws(()=>reimbursementPayload(legacy,form,[{id:9,kind:'payment',claim:5}]),/proof/);
 assert.throws(()=>reimbursementPayload(legacy,form,[]),/proof/);
});
