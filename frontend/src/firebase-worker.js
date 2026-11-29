import {initializeApp} from '@firebase/app';
import {getMessaging,onBackgroundMessage} from '@firebase/messaging/sw';
self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',event=>event.waitUntil(clients.claim()));
const stateCache='agrieldo-payroll-push-state-v1',stateUrl=new URL('__workforce_push_state__',self.registration.scope).href;
let sequence=Promise.resolve();
function enqueue(action){const next=sequence.then(action);sequence=next.catch(()=>{});return next}
self.addEventListener('message',event=>{
 if(event.data?.type!=='workforce-push-state')return;
 event.waitUntil(enqueue(async()=>{
  const cache=await caches.open(stateCache);await cache.put(stateUrl,new Response(event.data.enabled?'enabled':'disabled'));
  if(!event.data.enabled)for(const item of await self.registration.getNotifications())if(item.tag.startsWith('workforce-'))item.close();
  event.ports?.[0]?.postMessage({ok:true});
 }));
});
const validId=id=>typeof id==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id);
self.addEventListener('notificationclick',event=>{
 const id=event.notification.data?.id;event.notification.close();if(!validId(id))return;
 const url=new URL(self.registration.scope);url.hash=`notification=${encodeURIComponent(id)}`;
 event.waitUntil(clients.matchAll({type:'window',includeUncontrolled:true}).then(async windows=>{const existing=windows.find(item=>new URL(item.url).origin===url.origin);if(existing){await existing.navigate(url.href);return existing.focus()}return clients.openWindow(url.href)}));
});
const config=JSON.parse(new URL(self.location.href).searchParams.get('config')||'{}');
const messaging=getMessaging(initializeApp(config));
onBackgroundMessage(messaging,payload=>enqueue(async()=>{
 const id=payload.data?.notification_id;if(!validId(id)||!['attendance','leave','expense','payroll','system'].includes(payload.data?.category))return;
 const enabled=await(await caches.open(stateCache)).match(stateUrl);if(!enabled||await enabled.text()!=='enabled')return;
 await self.registration.showNotification('Agrieldo Payroll',{body:'You have a new notification.',tag:`workforce-${id}`,data:{id}});
}));
