import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
const req=createRequire(import.meta.url);
const React=req('react');const {act,create}=req('react-test-renderer');const {transformSync}=req('@babel/core');
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const source=new URL('./ui/PayrollDateInput.jsx',import.meta.url);
async function setup(props={}){
 let opened,changes=[],dismissed=0,renderer;
 const code=transformSync(readFileSync(source,'utf8'),{babelrc:false,configFile:false,plugins:[req.resolve('@babel/plugin-transform-react-jsx'),req.resolve('@babel/plugin-transform-modules-commonjs')]}).code;
 const module={exports:{}};
 const imports={react:React,'react-native':{View:'View',Text:'Text',Modal:'Modal',Platform:{OS:'android'},Keyboard:{dismiss:()=>dismissed++}},'@react-native-community/datetimepicker':{__esModule:true,default:'NativePicker',DateTimePickerAndroid:{open:p=>opened=p}},'./PayrollButton':{__esModule:true,default:p=>React.createElement('Button',p)}};
 vm.runInNewContext(code,{module,exports:module.exports,require:n=>imports[n],console});
 await act(async()=>{renderer=create(React.createElement(module.exports.default,{label:'Joining date',value:'2026-11-25',onChangeText:v=>changes.push(v),...props}));});
 const button=()=>renderer.root.findAllByType('Button')[0];
 return {renderer,button,changes,opened:()=>opened,dismissed:()=>dismissed};
}
test('date selection opens calendar and emits an API date without timezone shifts',async()=>{
 for(const zone of ['Pacific/Kiritimati','America/Los_Angeles']){
  const previous=process.env.TZ;process.env.TZ=zone;
  try{
   const f=await setup();await act(async()=>f.button().props.onPress());
   assert.equal(f.opened().mode,'date');assert.equal(f.opened().value.getFullYear(),2026);assert.equal(f.opened().value.getMonth(),10);assert.equal(f.opened().value.getDate(),25);
   await act(async()=>f.opened().onValueChange({},new Date(2026,10,27,0,0)));
   assert.deepEqual(f.changes,['2026-11-27']);assert.equal(f.dismissed(),1);
   await act(async()=>f.renderer.unmount());
  }finally{if(previous===undefined)delete process.env.TZ;else process.env.TZ=previous;}
 }
});
test('cancel preserves existing value and Clear removes it explicitly',async()=>{
 const f=await setup();await act(async()=>f.button().props.onPress());
 await act(async()=>f.opened().onDismiss?.());assert.deepEqual(f.changes,[]);
 await act(async()=>f.renderer.root.findAllByType('Button').find(n=>n.props.title==='Clear date').props.onPress());assert.deepEqual(f.changes,['']);
 await act(async()=>f.renderer.unmount());
});
test('picker respects date restrictions and remains disabled while saving',async()=>{
 const f=await setup({value:'',minimumDate:'2026-11-01',maximumDate:'2026-11-25'});
 await act(async()=>f.button().props.onPress());assert.equal(f.opened().maximumDate.getDate(),25);assert.equal(f.opened().minimumDate.getDate(),1);
 assert.ok(f.opened().value>=f.opened().minimumDate&&f.opened().value<=f.opened().maximumDate);
 await act(async()=>f.renderer.unmount());
 const g=await setup({editable:false});assert.equal(g.button().props.disabled,true);
 await act(async()=>g.button().props.onPress());assert.equal(g.opened(),undefined);
 await act(async()=>g.renderer.unmount());
});
