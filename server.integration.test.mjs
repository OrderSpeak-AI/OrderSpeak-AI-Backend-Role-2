import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createServer} from 'node:http';
import {once} from 'node:events';
import {setTimeout as delay} from 'node:timers/promises';
import {dirname} from 'node:path';
import {fileURLToPath} from 'node:url';

const root=dirname(fileURLToPath(import.meta.url));
async function freePort(){
 const s=createServer();s.listen(0,'127.0.0.1');await once(s,'listening');const p=s.address().port;await new Promise(r=>s.close(r));return p;
}
async function waitFor(url,child){
 for(let i=0;i<80;i++){
  if(child.exitCode!==null)throw new Error('Node server exited before becoming ready.');
  try{const r=await fetch(url);if(r.ok)return}catch{}
  await delay(100);
 }
 throw new Error('Node server did not start in time.');
}
test('voice API transcribes audio and routes transcript through product clarification',async t=>{
 const speech=createServer(async(req,res)=>{
  if(req.url==='/health'){res.writeHead(200,{'Content-Type':'application/json'});return res.end('{"status":"healthy"}')}
  let bytes=0;for await(const chunk of req)bytes+=chunk.length;
  res.writeHead(200,{'Content-Type':'application/json'});
  res.end(JSON.stringify({status:'success',text:'2 cartons Dalda oil aur 5 packets cheeni',received_bytes:bytes}));
 });
 speech.listen(0,'127.0.0.1');await once(speech,'listening');
 const speechPort=speech.address().port,appPort=await freePort();
 const child=spawn(process.execPath,['server.js'],{cwd:root,env:{...process.env,PORT:String(appPort),WHISPER_URL:`http://127.0.0.1:${speechPort}/transcribe`,GROQ_API_KEY:'',GROQ_CHAT_MODEL:''},stdio:'ignore'});
 t.after(async()=>{child.kill();await new Promise(r=>speech.close(r))});
 const base=`http://127.0.0.1:${appPort}`;
 await waitFor(base+'/api/state',child);
 const cfg=await (await fetch(base+'/api/config')).json();assert.equal(cfg.voice,true);assert.equal(cfg.voiceProvider,'local-whisper');
 const audio=Buffer.from('test-audio-payload');
 const response=await fetch(base+'/api/chat/voice',{method:'POST',headers:{'Content-Type':'audio/wav','X-Filename':'voice.wav'},body:audio});
 assert.equal(response.status,200);
 const result=await response.json();
 assert.equal(result.text,'2 cartons Dalda oil aur 5 packets cheeni');
 assert.equal(result.order_result.pending.length,2);
 const version=result.order_result.version;
 const picked=await fetch(base+'/api/chat/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({type:'pick',id:'D001',version})});
 const order=await picked.json();
 assert.equal(order.draft.total,7870);
 assert.equal(order.draft.ready,true);
});
