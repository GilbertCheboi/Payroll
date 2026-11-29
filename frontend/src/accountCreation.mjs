export const emptyAccount=()=>({username:'',first_name:'',last_name:'',email:'',phone_number:'',password:''});
export function accountOnlyPayload(form){
 const username=String(form.username||'').trim();
 if(!username)throw Error('Enter a username.');
 if(!form.password)throw Error('Enter a password.');
 return {username,first_name:String(form.first_name||'').trim(),last_name:String(form.last_name||'').trim(),email:String(form.email||'').trim(),phone_number:String(form.phone_number||'').trim()||null,password:form.password,role:'EMPLOYEE'};
}
