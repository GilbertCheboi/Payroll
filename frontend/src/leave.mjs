export function leaveSubmission(form){const data={leave_type:form.leave_type,start_date:form.start_date,end_date:form.end_date,reason:form.reason,notice_category:form.notice_category};if(form.relief_employee)data.relief_employee=Number(form.relief_employee);if(form.handover_notes)data.handover_notes=form.handover_notes;if(form.notice_category!=='planned')data.notice_exception_reason=form.notice_exception_reason;return data;}
export function leaveTarget(type,id){return type==='leave'&&/^\d+$/.test(String(id))?String(id):null;}
export function leaveAction(action,form={}){
 const reason=String(form.reason||'').trim();
 if(['approve','reject'].includes(action))return {endpoint:action,payload:{reason,...(form.delegation?{delegation:Number(form.delegation)}:{})}};
 if(['accept_handover','decline_handover'].includes(action))return {endpoint:'handover',payload:{decision:action==='accept_handover'?'accept':'decline',reason}};
 if(['notice_approve','notice_reject'].includes(action))return {endpoint:'notice-exception',payload:{decision:action==='notice_approve'?'approve':'reject',reason}};
 if(action==='renominate')return {endpoint:'renominate',payload:{relief_employee:Number(form.relief_employee),handover_notes:form.handover_notes||''}};
 if(action==='waive_handover')return {endpoint:'waive-handover',payload:{reason}};
 if(action==='cancel')return {endpoint:'cancel',payload:{reason}};
 throw new Error('Choose a valid leave action.');
}
