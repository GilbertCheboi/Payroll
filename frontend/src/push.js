import axios from 'axios';
import {initializeApp,getApps} from '@firebase/app';
import {getMessaging,getToken,deleteToken,onMessage,isSupported} from '@firebase/messaging';
import API from './api';
import {createWebPushLifecycle} from './webPushLifecycle.mjs';
let messaging,registration;
function capture(){
 const token=localStorage.getItem('access_token');if(!token)return null;
 const organization=localStorage.getItem('organization_id')||'';
 const client=axios.create({baseURL:API.defaults.baseURL,headers:{Authorization:`Bearer ${token}`,...(organization?{'X-Organization-ID':organization}:{})},timeout:20000});
 return {key:`${token}:${organization}`,request:async(path,{method,body})=>(await client.request({url:path,method,data:body})).data};
}
async function messageWorker(worker,enabled){
 if(!worker)return;
 await new Promise((resolve,reject)=>{const channel=new MessageChannel();const timer=setTimeout(()=>{channel.port1.close();reject(Error('Notification worker did not respond.'))},5000);channel.port1.onmessage=()=>{clearTimeout(timer);channel.port1.close();resolve()};worker.postMessage({type:'workforce-push-state',enabled},[channel.port2]);});
}
const platform={
 async obtain(config){
  if(!window.isSecureContext||!('serviceWorker'in navigator)||!(await isSupported()))throw Error('This browser does not support push notifications on this connection.');
  if(!config?.push_configured||!config.web_config?.apiKey||!config.web_config?.projectId||!config.web_config?.messagingSenderId||!config.web_config?.appId||!config.web_vapid_key)throw Error('Browser push is not configured on the server.');
  if(await Notification.requestPermission()!=='granted')throw Error('Notification permission was not granted.');
  const path=import.meta.env.DEV?`${import.meta.env.BASE_URL}src/firebase-worker.js`:`${import.meta.env.BASE_URL}firebase-messaging-sw.js`;
  registration=await navigator.serviceWorker.register(`${path}?config=${encodeURIComponent(JSON.stringify(config.web_config))}`,{type:'module',scope:import.meta.env.BASE_URL});
  if(registration.installing){const worker=registration.installing;await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('Notification worker activation timed out.')),15000);const check=()=>{if(worker.state==='activated'){clearTimeout(timer);resolve()}if(worker.state==='redundant'){clearTimeout(timer);reject(Error('Notification worker could not activate.'))}};worker.addEventListener('statechange',check);check()});}
  const app=getApps().find(item=>item.name==='workforce')||initializeApp(config.web_config,'workforce');
  if(app.options.projectId!==config.web_config.projectId)throw Error('The notification project changed. Sign out and reload before enabling push.');
  messaging=getMessaging(app);const token=await getToken(messaging,{vapidKey:config.web_vapid_key,serviceWorkerRegistration:registration});
  if(!token)throw Error('The browser did not return a push token.');return token;
 },
 async setEnabled(enabled){
  if(!('serviceWorker'in navigator))return;
  const registrations=registration?[registration]:await navigator.serviceWorker.getRegistrations();
  for(const item of registrations){const worker=item.active;if(!worker)continue;const url=new URL(worker.scriptURL);if(url.origin!==location.origin||!/(firebase-messaging-sw\.js|src\/firebase-worker\.js)$/.test(url.pathname))continue;await messageWorker(worker,enabled)}
 },
 subscribe(callback){return messaging?onMessage(messaging,callback):()=>{}},
 async deleteToken(){const app=getApps().find(item=>item.name==='workforce');if(app&&await isSupported())await deleteToken(getMessaging(app));},
};
const lifecycle=createWebPushLifecycle({capture,platform,savedId:()=>localStorage.getItem('workforce_push_device_id'),onRegistered:id=>{if(id)localStorage.setItem('workforce_push_device_id',id);else localStorage.removeItem('workforce_push_device_id')}});
export const registerBrowserPush=(config,onForeground)=>lifecycle.enable(config,onForeground);
export const revokeLocalPush=()=>lifecycle.logout();
