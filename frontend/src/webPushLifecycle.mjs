// Serialize browser token ownership changes and reject late account/session work.
export function createWebPushLifecycle({capture,platform,onRegistered=()=>{},savedId=()=>null}){
 let generation=0,queue=Promise.resolve(),registration=null,stop;
 const enqueue=action=>{const result=queue.then(action);queue=result.catch(()=>{});return result};
 const current=(epoch,session)=>generation===epoch&&capture()?.key===session.key;
 async function revoke(item){if(!item)return;try{await item.session.request(`push-devices/${encodeURIComponent(item.id)}/`,{method:'DELETE'})}catch{}}
 return {
  enable(config,onForeground){const session=capture(),epoch=++generation;if(!session)return Promise.reject(Error('Sign in before enabling notifications.'));
   return enqueue(async()=>{
    if(!current(epoch,session))return ()=>{};
    const token=await platform.obtain(config);
    if(!current(epoch,session))return ()=>{};
    const saved=await session.request('push-devices/',{method:'POST',body:{token,platform:'web'}});
    const item={id:saved.id,session};
    if(!current(epoch,session)){await revoke(item);return ()=>{}}
    registration=item;await platform.setEnabled(true);
    if(!current(epoch,session)){await platform.setEnabled(false);await revoke(item);registration=null;return ()=>{}}
    stop?.();const unsubscribe=platform.subscribe(()=>{if(current(epoch,session))onForeground?.()});stop=unsubscribe;onRegistered(item.id);
    return ()=>{unsubscribe();if(stop===unsubscribe)stop=null};
   });
  },
  logout(){generation++;stop?.();stop=null;const session=capture(),id=savedId();const disabled=platform.setEnabled(false).catch(()=>{});
   return enqueue(async()=>{await disabled;await revoke(registration||id&&session&&{id,session});registration=null;await platform.deleteToken().catch(()=>{});onRegistered(null)});
  },
  idle:()=>queue,
 };
}
