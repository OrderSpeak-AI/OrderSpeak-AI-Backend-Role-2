import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {mkdtemp,rm} from 'node:fs/promises';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import vm from 'node:vm';
import {notesApi} from './api.mjs';
import {localStore} from './local.mjs';
const file=readFileSync(new URL('voice.html',import.meta.url),'utf8');
const audio=Buffer.alloc(100);
audio.write('RIFF');audio.write('WAVE',8);
const root='https://example.test/api/voice-notes',id='a'.repeat(32);
const call=(m='GET',uid=id,body=null,headers={})=>new Request(root+(uid?'/'+uid:''),{method:m,body,headers:{'X-OrderSpeak':'voice-v1','Content-Type':'audio/wav',...headers}});
async function temporary(t){
 const dir=await mkdtemp(join(tmpdir(),'orderspeak-test-'));
 t.after(()=>rm(dir,{recursive:true,force:true}));return localStore(dir);
}
test('store, retry, retrieve exact bytes, seek and delete',async t=>{
 const store=await temporary(t);
 const run=req=>notesApi(req,store,'local-demo');
 assert.equal((await run(call('PUT',id,audio))).status,201);
 assert.equal((await run(call('PUT',id,audio))).status,200);
 assert.equal((await run(call('PUT',id,Buffer.concat([audio,audio])))).status,409);
 const list=await (await run(call('GET',''))).json();assert.equal(list.notes.length,1);
 assert.deepEqual(Buffer.from(await (await run(call())).arrayBuffer()),audio);
 const partial=await run(call('GET',id,null,{Range:'bytes=0-1'}));
 assert.equal(partial.status,206);assert.equal(await partial.text(),'RI');
 assert.equal((await run(call('DELETE'))).status,200);assert.equal((await run(call())).status,404);
});
test('bad file, invalid ID, cross-site upload and oversized requests fail',async t=>{
 const store=await temporary(t);
 const run=r=>notesApi(r,store,'local-demo');
 assert.equal((await run(call('PUT',id,'bad'))).status,415);
 assert.equal((await run(call('PUT','bad-id',audio))).status,404);
 assert.equal((await run(call('PUT',id,audio,{'sec-fetch-site':'cross-site'}))).status,403);
 assert.equal((await run(call('PUT',id,audio,{'content-length':'10485761'}))).status,413);
});
function simulatedPage(deny=false){
 class Element{
  constructor(){this.dataset={};this.children=[];this.hidden=false}
  append(...nodes){this.children.push(...nodes)}
  replaceChildren(...nodes){this.children=nodes}
  setAttribute(){} removeAttribute(){} pause(){} load(){} focus(){} getContext(){return null}
 }
 const nodes=Object.fromEntries([...file.matchAll(/ id="([^"]+)"/g)].map(m=>[m[1],new Element()]));
 const document={documentElement:{dataset:{storage:'node'}},getElementById:k=>nodes[k],createElement:()=>new Element(),querySelectorAll:()=>[],addEventListener(){}};
 const state={stopped:false,uploads:[],requests:0,processed:[]};
 const track={stop(){state.stopped=true}};
 const navigator={mediaDevices:{getUserMedia:async options=>{
   state.requests++;assert.equal(options.audio,true);assert.equal(options.video,false);
   if(deny)throw Object.assign(new Error('blocked'),{name:'NotAllowedError'});
   return {getTracks:()=>[track],getAudioTracks:()=>[track]};
 }}};
 class Recorder{
  constructor(){this.mimeType='audio/wav';this.state='inactive'}
  start(){this.state='recording'}
  stop(){this.state='inactive';queueMicrotask(()=>{this.ondataavailable({data:new Blob([audio])});this.onstop()})}
 }
 const fetch=async(path,options)=>{
  if(path==='/api/chat/voice'){
   state.processed.push(options.body);
   return Response.json({text:'2 cartons Dalda oil',order_result:{messages:[{text:'Please choose oil variant.'}],draft:{lines:[],total:0}}});
  }
  if(options.method==='PUT'){
   state.uploads.push(options.body);state.id=path.split('/').at(-1);
   return Response.json({note:{id:state.id,type:'audio/wav',created:Date.now()}});
  }
  return Response.json({notes:state.id?[{id:state.id,created:Date.now(),type:'audio/wav'}]:[]});
 };
 const window={MediaRecorder:Recorder,isSecureContext:true,addEventListener(){}};
 const context={window,self:window,top:window,document,navigator,crypto,MediaRecorder:Recorder,location:{hash:''},URL,Intl,Blob,fetch,AbortController,setTimeout,clearTimeout,setInterval:()=>1,clearInterval(){}};
 vm.runInNewContext(file.split('<script>')[1].split('</script>')[0],context);
 return {nodes,state};
}
test('microphone preview is local until Send is explicitly pressed',async()=>{
 const {nodes,state}=simulatedPage();
 assert.equal(state.requests,0);await nodes.record.onclick();assert.equal(nodes.recording.hidden,false);
 nodes.stop.onclick();await new Promise(r=>setImmediate(r));
 assert.ok(state.stopped);assert.equal(nodes.preview.hidden,false);assert.equal(state.uploads.length,0);
 await Promise.all([nodes.send.onclick(),nodes.send.onclick()]);
 assert.equal(state.uploads.length,1);assert.deepEqual(Buffer.from(await state.uploads[0].arrayBuffer()),audio);assert.equal(state.processed.length,1);assert.equal(Buffer.from(await state.processed[0].arrayBuffer()).length,audio.length);
 nodes.inbox.onclick();assert.match(nodes.subtitle.textContent,/1 voice note/);
});
test('discard stops the microphone and does not upload',async()=>{
 const {nodes,state}=simulatedPage();
 await nodes.record.onclick();nodes.cancel.onclick();await new Promise(r=>setImmediate(r));
 assert.equal(state.stopped,true);assert.equal(nodes.idle.hidden,false);assert.equal(state.uploads.length,0);
});
test('denied microphone keeps upload available',async()=>{
 const {nodes,state}=simulatedPage(true);
 await nodes.record.onclick();assert.match(nodes.alert.textContent,/Microphone/);
 assert.equal(nodes.idle.hidden,false);assert.equal(state.uploads.length,0);
});
