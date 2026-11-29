import { uuidPattern } from './workforce.mjs';
function cents(value) { const match = /^(\d{1,12})(?:\.(\d{1,2}))?$/.exec(String(value ?? '')); if (!match) throw new Error('Use a valid amount with at most two decimal places.'); return BigInt(match[1]) * 100n + BigInt((match[2] || '').padEnd(2, '0')); }
export function reimbursementPayload(claim, form, documents = []) {
  if (!claim.available_actions?.includes('reimburse') || claim.status !== 'approved') throw new Error('Reimbursement is not available. Refresh the approved claim.');
  const expected = claim.approved_amount ?? claim.total;
  if (cents(form.amount) !== cents(expected)) throw new Error('Record the exact approved amount.');
  if (!['mpesa','bank','cash'].includes(form.method)) throw new Error('Choose a payment method.');
  if (!/^\d{4}-\d{2}-\d{2}$/.test(form.paid_on || '') || form.paid_on < claim.duty_date) throw new Error('Choose a payment date on or after the duty date.');
  const payload = { amount: String(form.amount), method: form.method, paid_on: form.paid_on, reference: form.reference?.trim() || '', remarks: form.remarks?.trim() || '' };
  if (claim.workflow_kind === 'staged' && !payload.reference) throw new Error('A payment reference is required.');
  if (claim.workflow_kind === 'staged' || (form.proof != null && String(form.proof) !== '')) {
    const proof = documents.find(row => String(row.id) === String(form.proof) && row.kind === 'payment' && (row.claim == null || String(row.claim) === String(claim.id)));
    if (!proof) throw new Error('Upload and choose this claim’s private payment proof.');
    payload.proof = proof.id;
  }
  return payload;
}
export function expenseReview(claim, decision, note = '', delegation = '') {
  const action = { approved: 'approve', returned: 'return', rejected: 'reject' }[decision];
  if (!action || !claim.available_actions?.includes(action)) throw new Error('This review action is not available for the current stage.');
  if (decision !== 'approved' && !note.trim()) throw new Error('Provide a return or rejection reason.');
  const body = { decision, note: note.trim() };
  if (delegation) { if (!/^[1-9]\d*$/.test(delegation)) throw new Error('Choose a valid delegation.'); body.delegation = Number(delegation); }
  return body;
}
export function approvalTarget(item) {
  const id = String(item?.id ?? '');
  if (!/^[1-9]\d{0,18}$/.test(id) && !uuidPattern.test(id)) return null;
  const path = typeof item.url === 'string' ? item.url.replace(/^\/api\//, '') : '';
  const expected = item.kind === 'expense' ? `expenses/${id}/` : item.kind === 'leave' ? `leaves/${id}/` : item.kind === 'attendance' ? `attendance/reviews/${id}/` : null;
  return expected && path === expected ? { page: {expense:'expenses',leave:'leave',attendance:'attendance'}[item.kind], path } : null;
}
export function explicitAllocation(form) {
  if (!/^[1-9]\d*$/.test(String(form.employee || ''))) throw new Error('Choose an employee profile.');
  if (!/^\d{4}$/.test(form.year) || Number(form.year) < 1 || !/^\d+$/.test(form.days) || Number(form.days) > 366 || !form.reason?.trim()) throw new Error('Enter a valid year, 0–366 allocated days and a change reason.');
  return { employee_profile:Number(form.employee),leave_type:form.leave_type,year:Number(form.year),days:Number(form.days),reason:form.reason.trim() };
}
