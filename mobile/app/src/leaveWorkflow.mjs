function calendar(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value || '')) throw new Error('Choose a valid calendar date.');
  const date = new Date(`${value}T12:00:00Z`);
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== value) throw new Error('Choose a valid calendar date.');
  return date;
}
export function noticeCalendarDays(start, today) { return Math.round((calendar(start) - calendar(today)) / 86400000); }
export function prepareLeave(form, policy = {}) {
  calendar(form.start_date); calendar(form.end_date);
  if (form.end_date < form.start_date) throw new Error('The end date must follow the start date.');
  if (!form.reason?.trim()) throw new Error('Provide a leave reason.');
  const category = form.notice_category || (form.leave_type === 'SICK' ? 'sick' : ['MATERNITY','PATERNITY'].includes(form.leave_type) ? 'protected' : 'planned');
  if (category === 'planned' && !/^[1-9]\d*$/.test(String(form.relief_employee || ''))) throw new Error('Select an eligible relief nominee from your department.');
  if (category !== 'planned' && !form.notice_exception_reason?.trim()) throw new Error('Provide a justification for the notice exception.');
  if (category === 'planned' && policy.today && Number.isInteger(policy.planned_leave_notice_days) && noticeCalendarDays(form.start_date, policy.today) < policy.planned_leave_notice_days) throw new Error(`Planned leave requires ${policy.planned_leave_notice_days} calendar days of notice.`);
  return { leave_type: form.leave_type, start_date: form.start_date, end_date: form.end_date, reason: form.reason.trim(), notice_category: category,
    handover_notes: form.handover_notes?.trim() || '', ...(form.relief_employee ? { relief_employee: Number(form.relief_employee) } : {}), ...(category !== 'planned' ? { notice_exception_reason: form.notice_exception_reason.trim() } : {}) };
}
export function leaveDecision(row, action, reason = '', delegation = '') {
  if (row.status !== 'PENDING' || !row.available_actions?.includes(action)) throw new Error('This action is not available for the current leave request. Refresh it.');
  if (action !== 'approve' && action !== 'accept_handover' && !reason.trim()) throw new Error('Provide a decision reason.');
  const body = { reason: reason.trim() };
  let route = action;
  if (['accept_handover','decline_handover'].includes(action)) { route = 'handover'; body.decision = action === 'accept_handover' ? 'accept' : 'decline'; }
  if (action === 'waive_handover') route = 'waive-handover';
  if (['approve_notice_exception','reject_notice_exception'].includes(action)) { route = 'notice-exception'; body.decision = action === 'approve_notice_exception' ? 'approve' : 'reject'; }
  if (delegation && ['approve','reject'].includes(action)) { if (!/^[1-9]\d*$/.test(delegation)) throw new Error('Choose a valid delegation ID.'); body.delegation = Number(delegation); }
  return { path: `leaves/${row.id}/${route}/`, body };
}
