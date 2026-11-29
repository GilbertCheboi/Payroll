export const organizationRoles = ['ADMIN','HR','EMPLOYEE','ACCOUNTANT','FINANCE_MANAGER','GENERAL_MANAGER','DIRECTOR','DEPARTMENT_MANAGER'];
function roles(values) { if (!Array.isArray(values)||!values.length||values.some(value=>!organizationRoles.includes(value))||new Set(values).size!==values.length) throw new Error('Choose distinct recognized organization roles.'); return values; }
function id(value, label) { if (!/^[1-9]\d*$/.test(String(value||''))) throw new Error(`Choose ${label}.`); return Number(value); }
function dateTime(form,field) { const date=form[field+'_date'],time=form[field+'_time'];if(!/^\d{4}-\d{2}-\d{2}$/.test(date||'')||!/^\d{2}:\d{2}$/.test(time||''))throw new Error('Choose the date and time.');const value=new Date(`${date}T${time}:00`);if(!Number.isFinite(value.getTime()))throw new Error('Choose a valid date and time.');return value.toISOString(); }
export function adminPayload(kind, form, reason) {
  if(!reason?.trim())throw new Error('Provide an audit change reason.');
  let body={};
  if(kind==='memberships'){body={user:id(form.user,'an account'),roles:roles(form.roles),active:form.active!==false};for(const field of ['department','branch','reporting_manager'])body[field]=form[field]?id(form[field],field):null;}
  if(['branches','costCentres'].includes(kind)){if(!form.name?.trim()||!form.code?.trim())throw new Error('Provide a name and code.');body={name:form.name.trim(),code:form.code.trim()};}
  if(kind==='policies'){
    const booleans=['geofence_enabled','outside_reason_required','allow_legacy_qr','reminder_enabled'];
    const numbers=['qr_max_age_seconds','max_location_accuracy_metres','planned_leave_notice_days','late_grace_minutes','checkout_reminder_hours','overdue_approval_hours'];
    for(const field of booleans)if(field in form)body[field]=!!form[field];
    for(const field of numbers)if(field in form){if(!/^\d+$/.test(String(form[field])))throw new Error('Policy values must be whole nonnegative numbers.');body[field]=Number(form[field]);}
    if('time_zone'in form)body.time_zone=form.time_zone;
    if('workday_start'in form)body.workday_start=form.workday_start?form.workday_start.slice(0,5)+':00':null;
  }
  if(kind==='workflows'){
    if(!['expense','leave'].includes(form.kind))throw new Error('Choose an approval workflow kind.');
    if(!Array.isArray(form.stages)||new Set(form.stages).size!==form.stages.length)throw new Error('Approval stages must be distinct.');
    body={kind:form.kind,stages:roles(form.stages),category:form.category||'',exception_reason:form.exception_reason||'',active:form.active!==false};
    for(const field of ['department','branch'])body[field]=form[field]?id(form[field],field):null;
    for(const field of ['amount_min','amount_max']){if(form[field]!==''&&form[field]!=null&&!/^\d+(?:\.\d{1,2})?$/.test(String(form[field])))throw new Error('Use valid amount bounds.');body[field]=form[field]||null;}
  }
  if(kind==='delegations'){
    body={principal:id(form.principal,'the principal membership'),delegate:id(form.delegate,'the delegated membership'),role:form.role,starts_at:dateTime(form,'starts_at'),ends_at:dateTime(form,'ends_at'),active:form.active!==false};
    if(body.principal===body.delegate||!organizationRoles.includes(body.role)||body.role==='EMPLOYEE')throw new Error('Choose distinct approval memberships and an approval role.');
    if(body.starts_at>=body.ends_at)throw new Error('An increasing bounded date interval is required.');
    for(const field of ['department','branch'])body[field]=form[field]?id(form[field],field):null;
  }
  if(kind==='invitations'){if(!/^\S+@\S+\.\S+$/.test(form.email||''))throw new Error('Enter the invitee account email.');body={email:form.email.trim(),roles:roles(form.roles),expires_at:dateTime(form,'expires_at')};}
  return {...body,reason:reason.trim()};
}
