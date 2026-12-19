'use strict';
// Local prototype server. It is deliberately bound to loopback and holds one demo retailer in memory.
const http=require('node:http'),fs=require('node:fs'),path=require('node:path');
const E=require('./engine');
const voice=import('./local.mjs').then(({localStore,handleNotes})=>({
  handleNotes, bucket:localStore(path.join(require('node:os').homedir(),'.orderspeak-demo','voice-notes'))
}));
const key=process.env.GROQ_API_KEY,model=process.env.GROQ_CHAT_MODEL;
const port=Number(process.env.PORT||8787);
let state=E.createState();E.intro(state);state.mode='server';
let inFlight=false;
const assets={'/':['index.html','text/html; charset=utf-8'],'/engine.js':['engine.js','text/javascript; charset=utf-8'],'/ui.js':['ui.js','text/javascript; charset=utf-8']};
function out(res,status,data){res.writeHead(status,{'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store'});res.end(JSON.stringify(data))}
async function read(req,max){const parts=[];let bytes=0;for await(const chunk of req){bytes+=chunk.length;if(bytes>max)throw Object.assign(new Error('File or request too large.'),{status:413});parts.push(chunk)}return Buffer.concat(parts)}
async function groq(endpoint,body,headers={}){const r=await fetch('https://api.groq.com/openai/v1/'+endpoint,{method:'POST',headers:{Authorization:'Bearer '+key,...headers},body,signal:AbortSignal.timeout(25000)});if(!r.ok)throw new Error('AI provider returned HTTP '+r.status+'. Check the configured key, model, or limits.');return r.json()}
async function processText(text){
 // Use validated local parsing for ordinary requests and all business actions. AI only proposes an order.
 if(key&&model&&!state.pending.length){
  const q=E.normalize(text);
  const protectedCommand=/confirm|cancel|repeat|last week|haft|price|rate|stock|available|invoice|history|budget|remove|delete|change|replace|increase|decrease|halve|double|پچھلے|ریٹ|قیمت/.test(q);
  const parsed=E.split(text).map(t=>E.parse(state,t));
  const clearlyParsed=parsed.length&&parsed.every(p=>p.candidates.length===1&&p.qty&&p.unit);
  if(!protectedCommand&&!clearlyParsed&&parsed.every(p=>!p.candidates.length)){
   try{
    const catalog=state.catalog.map(({id,name,size,unit,pack})=>({id,name,size,unit,pack}));
    const result=await groq('chat/completions',JSON.stringify({model,temperature:0,response_format:{type:'json_object'},messages:[{role:'system',content:'You extract draft grocery orders. Never confirm, cancel, change inventory, or calculate prices. Only propose items if every requested product exactly matches the supplied catalogue, and the customer explicitly specifies a positive whole quantity and unit. Ask for clarification for uncertain products, units, sizes, multiple matches, non-order requests or unsupported operations. Return JSON {"items":[{"id":"catalog product ID","qty":2,"unit":"carton or unit"}]} or {"items":[]}. Output no other fields. Catalogue: '+JSON.stringify(catalog)},{role:'user',content:text}]}),{'Content-Type':'application/json'});
    const proposal=JSON.parse(result.choices[0].message.content);
    if(Array.isArray(proposal.items)&&proposal.items.length){E.user(state,text);return E.propose(state,proposal.items)}
   }catch(e){console.warn('Model unavailable; using local matching.',e.message)}
  }
 }
 return E.handleText(state,text)
}
const server=http.createServer(async(req,res)=>{
 const url=new URL(req.url,'http://localhost');const p=url.pathname;
 res.setHeader('X-Content-Type-Options','nosniff');res.setHeader('Referrer-Policy','no-referrer');
 try{
  // Protect the local demo against cross-origin writes. Only same-origin browser requests are accepted.
  if(req.method==='POST'&&req.headers.origin&&req.headers.origin!=='http://'+req.headers.host)return out(res,403,{error:'Cross-origin request rejected.'});
  if(p==='/voice.html'&&req.method==='GET'){
   const page=fs.readFileSync(path.join(__dirname,'voice.html'),'utf8').replace('data-storage="browser"','data-storage="node"');
   res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','Permissions-Policy':'microphone=(self), camera=()'});
   return res.end(page);
  }
  if(p==='/api/voice-notes'||p.startsWith('/api/voice-notes/')){
   if(!['127.0.0.1','localhost'].includes((req.headers.host||'').split(':')[0]))return out(res,403,{error:'Local access only.'});
   if(['PUT','DELETE'].includes(req.method)&&req.headers.origin&&req.headers.origin!=='http://'+req.headers.host)return out(res,403,{error:'Cross-origin request rejected.'});
   const {handleNotes,bucket}=await voice;
   try {return await handleNotes(req,res,bucket)}catch{return out(res,503,{error:'Could not access the local voice inbox. Check local storage.'})}
  }
  if(req.method==='GET'&&assets[p]){let [f,type]=assets[p];let content=fs.readFileSync(path.join(__dirname,f));if(p==='/')content=content.toString().replace('<html lang="en">','<html lang="en" data-server="true">');res.writeHead(200,{'Content-Type':type,'Cache-Control':'no-store'});return res.end(content)}
  if(req.method==='GET'&&p==='/api/config'){
    let localVoice=false;try{const base=(process.env.WHISPER_URL||'http://127.0.0.1:8000/transcribe').replace(/\/transcribe$/,'');const h=await fetch(base+'/health',{signal:AbortSignal.timeout(1200)});localVoice=h.ok}catch{}
    return out(res,200,{ai:!!(key&&model),voice:!!key||localVoice,voiceProvider:key?'groq':localVoice?'local-whisper':'unavailable'});
  }
  if(req.method==='GET'&&p==='/api/state')return out(res,200,E.view(state));
  if(req.method!=='POST')return out(res,404,{error:'Not found.'});
  if(inFlight)return out(res,409,{error:'Another operation is in progress. Try again.'});
  inFlight=true;
  try{
   if(p==='/api/chat/voice'){
    const bytes=await read(req,10*1024*1024);if(!bytes.length)return out(res,400,{error:'Audio is empty.'});
    const ext=(req.headers['x-filename']||'').toString().split('.').pop().toLowerCase();
    if(!['flac','mp3','mp4','mpeg','mpga','m4a','ogg','wav','webm','aac'].includes(ext))return out(res,400,{error:'Upload a supported audio file (AAC, MP3, WAV, OGG, M4A or WebM).'});
    let transcript='';
    if(key){
      const form=new FormData();form.set('model',process.env.GROQ_VOICE_MODEL||'whisper-large-v3-turbo');form.set('response_format','json');
      form.set('file',new Blob([bytes],{type:req.headers['content-type']||'application/octet-stream'}),'voice.'+ext);
      const result=await groq('audio/transcriptions',form);transcript=String(result.text||'').trim();
    }else{
      const form=new FormData();form.set('file',new Blob([bytes],{type:req.headers['content-type']||'application/octet-stream'}),'voice.'+ext);
      let response;
      try{response=await fetch(process.env.WHISPER_URL||'http://127.0.0.1:8000/transcribe',{method:'POST',body:form,signal:AbortSignal.timeout(180000)})}
      catch{return out(res,503,{error:'Local Urdu speech service is not running. Start it with start-backend.ps1, then retry.'})}
      const result=await response.json().catch(()=>({}));
      if(!response.ok)return out(res,response.status,{error:result.detail||result.error||'Local speech recognition failed.'});
      transcript=String(result.text||'').trim();
    }
    if(!transcript)return out(res,422,{error:'No speech was detected. Record again or upload a clearer audio file.'});
    const order_result=await processText(transcript);
    return out(res,200,{text:transcript,order_result});
   }
   if(!['/api/chat/message','/api/chat/action','/api/reset'].includes(p))return out(res,404,{error:'Not found.'});
   if(!String(req.headers['content-type']).startsWith('application/json'))return out(res,415,{error:'Send application/json.'});
   let body;try{body=JSON.parse((await read(req,32768)).toString())}catch(e){if(e.status)throw e;return out(res,400,{error:'Invalid JSON.'})}
   if(!body||typeof body!=='object'||Array.isArray(body))return out(res,400,{error:'Invalid request.'});
   if(p==='/api/reset'){state=E.createState();state.mode='server';return out(res,200,E.intro(state))}
   if(p==='/api/chat/message'){if(typeof body.text!=='string'||!body.text.trim()||body.text.length>1500)return out(res,400,{error:'Send a message of 1–1,500 characters.'});return out(res,200,await processText(body.text))}
   if(p==='/api/chat/action')return out(res,200,E.action(state,body));
  }finally{inFlight=false}
 }catch(e){out(res,e.status||502,{error:e.message||'Request failed.'})}
});
server.listen(port,'127.0.0.1',()=>console.log('OrderSpeak AI: http://127.0.0.1:'+port+' ('+(key?'voice configured':'offline rules')+')'));
