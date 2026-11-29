export function attendancePoints(shift){
 return [['Check-in',shift?.check_in_event],['Check-out',shift?.check_out_event]].flatMap(([kind,event])=>{
  if(event?.latitude===null || event?.longitude===null || event?.latitude===undefined || event?.longitude===undefined) return [];
  const lat=Number(event.latitude),lng=Number(event.longitude);
  return Number.isFinite(lat)&&Number.isFinite(lng)&&Math.abs(lat)<=90&&Math.abs(lng)<=180?[{kind,event,lat,lng}]:[];
 });
}
export function attendanceTarget(type,id){
 if(type==='attendance' && /^\d+$/.test(String(id))) return {view:'attendance',type:'shift',id:String(id)};
 if(type==='attendance_review' && /^[0-9a-f-]{36}$/i.test(String(id))) return {view:'attendance',type:'review',id:String(id)};
 return null;
}
export function reviewPayload(form,requestId){
 const result={kind:form.kind,action:form.action||'in',reason:form.reason,request_id:requestId};
 for(const key of ['employee','shift','site']) if(form[key])result[key]=Number(form[key]);
 if(form.proposed_at)result.proposed_at=new Date(form.proposed_at).toISOString();
 if(form.date)result.date=form.date;
 return result;
}
