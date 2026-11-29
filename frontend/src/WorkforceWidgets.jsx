import React from 'react';
import API from './api';
export const fieldClass='mt-1 block w-full rounded-xl border border-slate-600 bg-slate-950 px-3 py-2.5 text-white outline-none focus:border-orange-400';
export const panelClass='rounded-2xl border border-slate-700 bg-slate-900 p-5';
export const human=value=>String(value??'').replaceAll('_',' ').replace(/\b\w/g,c=>c.toUpperCase());
export function errorMessage(error){
 const walk=value=>Array.isArray(value)?value.map(walk).join(' '):value&&typeof value==='object'?Object.entries(value).map(([key,item])=>`${key==='detail'?'':human(key)+': '}${walk(item)}`).join(' · '):String(value??'');
 return error?.response?.data&&!(error.response.data instanceof Blob)?walk(error.response.data):'Unable to complete this request. Check your connection and try again.';
}
export function Field({label,children}){return <label className="block min-w-0 text-sm font-medium text-slate-200">{label}{children}</label>}
export function Notice({error,children}){return children?<p role={error?'alert':'status'} className={`rounded-xl border p-3 text-sm ${error?'border-red-700 bg-red-950 text-red-100':'border-emerald-700 bg-emerald-950 text-emerald-100'}`}>{children}</p>:null}
export function Button({children,secondary=false,className='',...props}){return <button {...props} className={`${secondary?'border border-slate-600 bg-slate-800 text-white':'bg-orange-500 text-slate-950'} rounded-xl px-4 py-2.5 font-semibold transition hover:brightness-110 disabled:cursor-wait disabled:opacity-50 ${className}`}>{children}</button>}
export function Status({value}){return <span className="inline-flex rounded-full border border-slate-600 bg-slate-800 px-3 py-1 text-xs font-semibold">{human(value||'Unknown')}</span>}
export function Timeline({items=[]}){return items.length?<ol className="space-y-3 border-l border-orange-500 pl-4">{items.map((item,index)=><li key={item.id||index}><strong className="block text-sm">{item.role?`${human(item.role)} · `:''}{human(item.action||item.decision)}</strong><p className="text-sm text-slate-300">{item.reason||item.note||'Recorded'}</p><time className="text-xs text-slate-400">{new Date(item.created_at||item.recorded_at).toLocaleString()}</time></li>)}</ol>:<p className="text-sm text-slate-400">No workflow history recorded.</p>}
export async function downloadPrivate(path,fallback='document'){
 const response=await API.get(path,{responseType:'blob'});const url=URL.createObjectURL(response.data);const a=document.createElement('a');a.href=url;
 const disposition=response.headers?.['content-disposition']||'';const match=disposition.match(/filename="?([^";]+)"?/i);a.download=(match?.[1]||fallback).split(/[\\/]/).pop();a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
