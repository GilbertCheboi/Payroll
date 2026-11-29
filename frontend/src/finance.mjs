export function expenseDraft(form){
 const data={purpose:form.purpose,duty_date:form.duty_date,payment_details:form.payment_details||''};
 for(const key of ['department','branch','cost_centre'])if(form[key])data[key]=Number(form[key]);else if(form.id)data[key]=null;
 return data;
}
export function financeTarget(type,id){return type==='expense'&&/^\d+$/.test(String(id))?String(id):null;}
export function expenseDecision(decision,note,delegation){
 if(!['approved','returned','rejected'].includes(decision))throw Error('Choose a valid review decision.');
 return {decision,note:note||'',...(delegation?{delegation:Number(delegation)}:{})};
}
