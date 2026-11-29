import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
const req=createRequire(import.meta.url);
const React=req('react');
const {act,create}=req('react-test-renderer');
const {transformSync}=req('@babel/core');
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const root=new URL('./',import.meta.url);
function loadRecords(){
 const code=transformSync(readFileSync(new URL('Management.jsx',root),'utf8'),{babelrc:false,configFile:false,plugins:[req.resolve('@babel/plugin-transform-react-jsx'),req.resolve('@babel/plugin-transform-modules-commonjs')]}).code;
 const module={exports:{}};
 const imports={react:React,'react-native':{View:'View',Text:'Text',ActivityIndicator:'ActivityIndicator',Alert:{alert(){}}},'./ui/PayrollButton':{default:p=>React.createElement('Button',p),__esModule:true},'./ui/PayrollDateInput':{default:p=>React.createElement('Input',{...p,accessibilityLabel:p.label}),__esModule:true},'./ui/PayrollTextInput':{default:p=>React.createElement('Input',p),__esModule:true},'./pagination.mjs':{fetchAllPages:async(request,path)=>request(path)},'./theme':{colors:{green:'green'}}};
 vm.runInNewContext(code,{module,exports:module.exports,require:n=>{if(!(n in imports))throw Error('Unexpected import '+n);return imports[n];},console});
 return module.exports.Records;
}
const textIn=node=>Array.isArray(node)?node.map(textIn).join(' '):typeof node==='string'?node:(node?.children||[]).map(textIn).join(' ');
async function form(postFailure){
 const calls=[];let renderer;
 const Records=loadRecords();
 const request=async(path,opts)=>{calls.push([path,opts]);if(opts?.method==='POST'){if(postFailure)throw Error(postFailure);return {id:99};}return path==='departments/'?[{id:1,name:'Operations'}]:[];};
 await act(async()=>{renderer=create(React.createElement(Records,{resource:'employees',request,submit:async fn=>{try{await fn();}catch{}},busy:false,styles:{},profile:{role:'ADMIN'}}));});
 const fill=async(label,value)=>act(async()=>renderer.root.findAllByType('Input').find(n=>n.props.accessibilityLabel===label).props.onChangeText(value));
 const button=()=>renderer.root.findAllByType('Button').find(n=>n.props.title==='Create record');
 return {renderer,fill,button,calls};
}
test('employee Create responds with required-field errors instead of silently disabling',async()=>{
 const f=await form();
 assert.equal(f.button().props.disabled,false);
 await act(async()=>f.button().props.onPress());
 assert.match(textIn(f.renderer.toJSON()),/Username is required/);
 assert.match(textIn(f.renderer.toJSON()),/Select a department/);
 assert.equal(f.calls.filter(([,o])=>o?.method==='POST').length,0);
 await act(async()=>f.renderer.unmount());
});
test('filled form identifies invalid KRA PIN and submits after it is corrected',async()=>{
 const f=await form();
 for(const [label,value] of Object.entries({'Username':'regression.employee','Phone number':'0712345678','Password':'Safe-Employee!789','Employee ID':'REG-1','Employee KRA PIN':'123456789','Joining date (YYYY-MM-DD)':'2026-11-25','Base salary':'50000'}))await f.fill(label,value);
 await act(async()=>f.renderer.root.findAllByType('Button').find(n=>n.props.title==='Operations').props.onPress());
 assert.equal(f.button().props.disabled,false);
 await act(async()=>f.button().props.onPress());
 assert.match(textIn(f.renderer.toJSON()),/KRA PIN.*one letter.*nine digits.*one letter/i);
 assert.equal(f.calls.filter(([,o])=>o?.method==='POST').length,0);
 await f.fill('Employee KRA PIN','A123456789B');
 await act(async()=>f.button().props.onPress());
 assert.equal(f.calls.filter(([,o])=>o?.method==='POST').length,1);
 assert.match(textIn(f.renderer.toJSON()),/Employee created/);
 await act(async()=>f.renderer.unmount());
});

test('server rejection stays beside Create and preserves the employee form',async()=>{
 const f=await form('phone_number: An account with this phone number already exists.');
 for(const [label,value] of Object.entries({'Username':'regression.employee','Phone number':'0712345678','Password':'Safe-Employee!789','Employee ID':'REG-1','Employee KRA PIN':'A123456789B','Joining date (YYYY-MM-DD)':'2026-11-25','Base salary':'50000'}))await f.fill(label,value);
 await act(async()=>f.renderer.root.findAllByType('Button').find(n=>n.props.title==='Operations').props.onPress());
 await act(async()=>f.button().props.onPress());
 assert.match(textIn(f.renderer.toJSON()),/phone_number: An account with this phone number already exists/);
 assert.equal(f.renderer.root.findAllByType('Input').find(n=>n.props.accessibilityLabel==='Username').props.value,'regression.employee');
 assert.equal(f.button().props.disabled,false);
 await act(async()=>f.renderer.unmount());
});
