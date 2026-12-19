(function(root,factory){if(typeof module==='object'&&module.exports) module.exports=factory();else root.OrderSpeak=factory();})(typeof globalThis!=='undefined'?globalThis:this,function(){
"use strict";
const seed=[
 {id:'D001',name:'Dalda Cooking Oil',size:'1 L',unit:'pouch',price:585,carton:3510,pack:6,stock:72,aliases:['dalda cooking oil','dalda','cooking oil','oil','tail','tel','دالڈا','تیل','کوکنگ آئل','ڈالٹا ویل','ڈالٹا آئل','ڈالڈا آئل','ڈالڈا تیل','ڈالٹا تیل','ڈالٹا','ڈالڈا'],category:'Oil'},
 {id:'D002',name:'Dalda Canola Oil',size:'1 L',unit:'pouch',price:620,carton:3720,pack:6,stock:18,aliases:['dalda canola oil','dalda','canola oil','canola','oil','tail','tel','دالڈا','تیل','کینولا','ڈالٹا ویل','ڈالٹا آئل','ڈالڈا آئل','ڈالڈا تیل','ڈالٹا تیل','ڈالٹا','ڈالڈا'],category:'Oil'},
 {id:'P001',name:'Pepsi',size:'1.5 L',unit:'bottle',price:170,carton:1020,pack:6,stock:36,aliases:['pepsi','پیپسی'],category:'Beverages'},
 {id:'P002',name:'Pepsi',size:'500 ml',unit:'bottle',price:85,carton:1020,pack:12,stock:144,aliases:['pepsi','پیپسی'],category:'Beverages'},
 {id:'S001',name:'White Sugar',size:'1 kg',unit:'packet',price:170,carton:1700,pack:10,stock:100,aliases:['white sugar','sugar','cheeni','chini','چینی'],category:'Staples'},
 {id:'R001',name:'Basmati Rice',size:'5 kg',unit:'bag',price:1450,carton:5800,pack:4,stock:32,aliases:['basmati rice','rice','chawal','چاول'],category:'Staples'},
 {id:'T001',name:'Tapal Danedar Tea',size:'450 g',unit:'packet',price:780,carton:4680,pack:6,stock:48,aliases:['tapal danedar tea','tapal','tea','chai','چائے','ٹپال'],category:'Beverages'},
 {id:'M001',name:'Olpers Milk',size:'1 L',unit:'pack',price:270,carton:3240,pack:12,stock:96,aliases:['olpers milk','olpers','milk','doodh','دودھ','اولپرز'],category:'Dairy'},
 {id:'F001',name:'Wheat Flour',size:'10 kg',unit:'bag',price:1090,carton:4360,pack:4,stock:40,aliases:['wheat flour','flour','atta','aata','آٹا'],category:'Staples'}
];
const clone=x=>JSON.parse(JSON.stringify(x));
const money=n=>new Intl.NumberFormat('en-PK',{maximumFractionDigits:2}).format(n);
const stamp=()=>new Date().toISOString();
const pdate=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Karachi',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
function lastWeekDate(){const x=new Date(pdate()+'T12:00:00Z');const weekday=(x.getUTCDay()+6)%7;x.setUTCDate(x.getUTCDate()-weekday-3);return x.toISOString().slice(0,10)}
function createState(){
 const historical=[{id:'D001',qty:2,unit:'carton'},{id:'S001',qty:10,unit:'unit'},{id:'P001',qty:2,unit:'carton'}];
 const s={catalog:clone(seed),draft:[],pending:[],version:0,lastConfirmed:null,orders:[],messages:[],retailer:'Ahmed General Store',mode:'demo'};
 s.orders.push({id:'OS-1001',date:lastWeekDate(),status:'Confirmed',lines:summary(s,historical).lines,total:10760,sample:true});
 s.orders[0].total=s.orders[0].lines.reduce((t,l)=>t+l.total,0);
 return s;
}
const get=(s,id)=>s.catalog.find(p=>p.id===id);
const name=p=>p.name+' · '+p.size;
const price=(p,u)=>u==='carton'?p.carton:p.price;
const multiplier=(p,u)=>u==='carton'?p.pack:1;
function summary(s,items=s.draft){
 const used={};for(const l of items){const p=get(s,l.id);if(!p)continue;used[p.id]=(used[p.id]||0)+l.qty*multiplier(p,l.unit)}
 const lines=items.map(l=>{const p=get(s,l.id);return {...l,name:p.name,size:p.size,unitLabel:l.unit==='carton'?'carton':p.unit,price:price(p,l.unit),total:price(p,l.unit)*l.qty,stock:p.stock,pack:p.pack,required:used[p.id],short:used[p.id]>p.stock}});
 return {lines,total:lines.reduce((t,l)=>t+l.total,0),ready:lines.length>0&&!s.pending.length&&lines.every(l=>!l.short)};
}
function view(s){return {catalog:clone(s.catalog),draft:summary(s),pending:clone(s.pending),version:s.version,messages:clone(s.messages),orders:clone(s.orders),retailer:s.retailer,mode:s.mode}}
function bot(s,text,actions=[]){s.messages.push({role:'assistant',text,actions});return view(s)}
function user(s,text){s.messages.push({role:'user',text})}
function touch(s){s.version++;s.lastConfirmed=null}
function upsert(s,item,replace=false){const row=s.draft.find(l=>l.id===item.id&&l.unit===item.unit);if(row)row.qty=replace?item.qty:row.qty+item.qty;else s.draft.push(clone(item));touch(s)}
function clear(s){s.draft=[];s.pending=[];touch(s)}
function draftResponse(s,prefix=''){
 const d=summary(s);
 if(s.pending.length)return ask(s,prefix);
 if(!d.lines.length)return bot(s,(prefix?prefix+'\n':'')+'Your draft is empty. Tell me which products you need.');
 const shorts=[...new Set(d.lines.filter(l=>l.short).map(l=>l.id))];
 if(shorts.length){
  const actions=[];const notices=shorts.map(id=>{const p=get(s,id);const lines=d.lines.filter(l=>l.id===id);const required=lines[0].required;const avail=lines.length===1?Math.floor(p.stock/multiplier(p,lines[0].unit)):null;if(avail!==null&&avail>0)actions.push({label:'Use '+avail+' '+(lines[0].unit==='carton'?'cartons':p.unit+'s')+' — '+name(p),type:'adjust',id,unit:lines[0].unit,qty:avail,version:s.version});return name(p)+': requested '+required+' single units, only '+p.stock+' available.';});
  return bot(s,[prefix,'Some items need attention.',...notices,'Choose an adjustment or edit the draft. Stock is unchanged.'].filter(Boolean).join('\n'),actions);
 }
 return bot(s,[prefix,'Your order is ready to review. Total Rs. '+money(d.total)+'. Please check the items and confirm when ready.'].filter(Boolean).join('\n'),[{label:'Confirm order',type:'confirm',version:s.version},{label:'Cancel draft',type:'cancel',version:s.version}]);
}
function normalize(t){
 const nums={'۰':'0','۱':'1','۲':'2','۳':'3','۴':'4','۵':'5','۶':'6','۷':'7','۸':'8','۹':'9','٠':'0','١':'1','٢':'2','٣':'3','٤':'4','٥':'5','٦':'6','٧':'7','٨':'8','٩':'9'};
 return String(t).toLowerCase().replace(/[۰-۹٠-٩]/g,c=>nums[c]).replace(/\b(one|aik|ek|two|do|three|teen|four|char|chaar|five|paanch|panch|six|che|chay|ten|das)\b/g,c=>({one:1,aik:1,ek:1,two:2,do:2,three:3,teen:3,four:4,char:4,chaar:4,five:5,paanch:5,panch:5,six:6,che:6,chay:6,ten:10})[c]).replace(/ایک/g,'1').replace(/دو(?=\s|$)/g,'2').replace(/تین/g,'3').replace(/چار/g,'4').replace(/پانچ|پاچ/g,'5').replace(/دس/g,'10').replace(/لیٹر|ليٹر|litres?|liters?|ltr\b/g,'l').replace(/کلو|kilograms?/g,'kg').replace(/ملی\s*لیٹر/g,'ml').replace(/\b(ml|kg|l|g)\b/g,'$1').trim();
}
const compact=t=>t.replace(/\s+/g,'');
function matches(s,t){
 const q=normalize(t);let candidates=s.catalog.filter(p=>p.aliases.some(a=>new RegExp('(?:^|[\\s,؛،.])'+a.replace(/[.*+?^$\x7b\x7d()|[\]\\]/g,'\\$&')+'(?=$|[\\s,؛،.])','i').test(q)));
 // If a specific oil variant was named, prefer that exact variant.
 if(/canola|کینولا/.test(q))candidates=candidates.filter(p=>p.id==='D002');
 if(/cooking oil|کوکنگ آئل/.test(q))candidates=candidates.filter(p=>p.id==='D001');
 const sizes=[...q.matchAll(/\b(\d+(?:\.\d+)?)\s*(ml|kg|l|g)\b/g)].map(m=>m[1]+m[2]);
 if(sizes.length)candidates=candidates.filter(p=>sizes.includes(compact(p.size.toLowerCase())));
 return candidates;
}
function qtyOf(t){const q=normalize(t).replace(/\b\d+(?:\.\d+)?\s*(ml|kg|l|g)\b/g,'');const ns=[...q.matchAll(/(?:^|\s)(\d+(?:\.\d+)?)(?=$|\s|[,.])/g)].map(m=>Number(m[1]));return ns.length===1&&Number.isInteger(ns[0])&&ns[0]>0&&ns[0]<=1000?ns[0]:null}
function unitOf(t){const q=normalize(t);if(/\b(cartons?|ctn|karton|cases?|boxes?)\b|کارٹن|کارتن|کٹن|ڈبے/.test(q))return 'carton';if(/\b(packets?|packs?|pieces?|bottles?|bags?|pouches?|units?)\b|پیکٹ|پکٹ|پیک|بوتل/.test(q))return 'unit';return null}
function parse(s,t){return {text:t,candidates:matches(s,t).map(p=>p.id),qty:qtyOf(t),unit:unitOf(t),id:null}}
function ask(s,prefix=''){
 const p=s.pending[0];let msg,actions=[];
 if(!p.candidates.length)msg='I could not match “'+p.text+'” to the demo catalogue. Type a product name from the catalogue, or skip this item explicitly.';
 else if(p.candidates.length>1&&!p.id){msg='Which product did you mean by “'+p.text+'”?';actions=p.candidates.map(id=>({label:name(get(s,id)),type:'pick',id,version:s.version}));}
 else {const prod=get(s,p.id||p.candidates[0]);p.id=prod.id;if(!p.qty)msg='How many '+name(prod)+' would you like? Include the unit, e.g. 2 cartons.';else if(!p.unit){msg='Do you mean '+p.qty+' '+prod.unit+'s or '+p.qty+' cartons of '+name(prod)+'?';actions=[{label:p.qty+' '+prod.unit+'s',type:'unit',unit:'unit',version:s.version},{label:p.qty+' cartons',type:'unit',unit:'carton',version:s.version}];}}
 actions.push({label:'Skip item',type:'skip',version:s.version});
 return bot(s,[prefix,msg].filter(Boolean).join('\n'),actions);
}
function advance(s,prefix=''){
 while(s.pending.length){const p=s.pending[0];if(!p.id&&p.candidates.length===1)p.id=p.candidates[0];if(!p.id||!p.qty||!p.unit)break;upsert(s,{id:p.id,qty:p.qty,unit:p.unit});s.pending.shift();touch(s)}
 return draftResponse(s,prefix)
}
function split(t){return String(t).split(/\s*(?:[,;،؛\n]+|\s+(?:aur|and|اور)\s+)\s*/i).map(x=>x.trim()).filter(Boolean)}
function repeat(s,t){
 const prev=s.orders.find(o=>o.sample);if(!prev)return bot(s,'No order from last week was found. Please make a new order.');
 if(s.draft.length||s.pending.length)return bot(s,'You have an active draft. Cancel it before repeating last week’s order.');
 const q=normalize(t);
 const items=prev.lines.map(({id,qty,unit})=>({id,qty,unit}));
 const oils=items.filter(i=>get(s,i.id).category==='Oil');
 if(/double|doubled|2\s*(?:x|times)|dugna|dug[a-z]*|دوگنا/.test(q)){
  if(!/oil|tail|tel|dalda|تیل/.test(q)||oils.length!==1)return bot(s,'Please specify the item to double. Try “repeat last week, oil double”.');
  oils[0].qty*=2;
 }
 if(/remove pepsi|pepsi.*(?:hata|remove)|(?:hata|remove).*pepsi/.test(q)){for(let i=items.length-1;i>=0;i--)if(get(s,items[i].id).name==='Pepsi')items.splice(i,1)}
 // Reject unsupported modifications, rather than silently accepting them.
 if(/budget|under|less than|zyada|kam|add|increase|decrease|halve|half|triple|change|replace|\bwithout\b/.test(q))return bot(s,'The demo can repeat the seeded order, double its oil, or remove Pepsi. Please repeat first, then edit the draft to make other changes.');
 s.draft=items;touch(s);return draftResponse(s,'I copied order '+prev.id+' from '+prev.date+' and applied the requested supported changes. Current prices and stock are checked. The old invoice is unchanged.');
}
function handleText(s,text){
 const raw=String(text||'').trim().slice(0,1500);if(!raw)return view(s);
 const q=normalize(raw);user(s,raw);
 if(/^(confirm|confirm order|yes confirm|order confirm kar dein|کنفرم)$/i.test(q))return action(s,{type:'confirm',version:s.version},false);
 if(/^(cancel|cancel draft|cancel order|draft cancel|منسوخ)$/i.test(q))return action(s,{type:'cancel',version:s.version},false);
 if(/^(skip|skip item)$/i.test(q)&&s.pending.length)return action(s,{type:'skip',version:s.version},false);
 if(s.pending.length){
  const p=s.pending[0];const found=matches(s,raw);
  if(found.length){const ids=found.map(x=>x.id);const intersection=p.candidates.filter(id=>ids.includes(id));p.candidates=intersection.length?intersection:ids;p.id=p.candidates.length===1?p.candidates[0]:null;}
  const n=qtyOf(raw),u=unitOf(raw);if(n)p.qty=n;if(u)p.unit=u;touch(s);return advance(s);
 }
 if(/last week|pichl[aeiy]*\s*(?:haft|haftay|hafte)|pichlay haftay|پچھلے ہفتے|repeat (?:last|previous|order)/.test(q))return repeat(s,raw);
 if(/\b(invoice|bill|history|previous orders|past orders)\b|پرانا بل/.test(q))return bot(s,'Your confirmed orders are available in Order history. Select an invoice to download the PDF.',[{label:'View order history',type:'history'}]);
 if(/\b(price|rate|stock|available|availability|kitna|kitne|kitni)\b|ریٹ|قیمت|دستیاب/.test(q)){
  const list=matches(s,raw);if(!list.length)return bot(s,'Which product should I check? You can also select a product in the catalogue.');
  return bot(s,list.map(p=>name(p)+'\nRs. '+money(p.price)+' / '+p.unit+' · Rs. '+money(p.carton)+' / carton ('+p.pack+' units)\nAvailable: '+p.stock+' units ('+Math.floor(p.stock/p.pack)+' full cartons)').join('\n\n'));
 }
 if(/^(hi|hello|hey|salam|assalamualaikum|assalam o alaikum|السلام علیکم)[!. ]*$/i.test(q))return bot(s,'Wa alaikum assalam! Tell me your products and quantities. You can also ask for prices, stock or last week’s order.');
 if(/^(catalog|catalogue|products|help|menu)$/.test(q))return bot(s,'Choose a product in the catalogue, or type a request such as “2 cartons Dalda cooking oil 1L aur 5 packets cheeni”.');
 if(/\b(budget|under|less than|zyada|remove|delete|reduce|decrease|increase|change|replace|only|without|not|never|don't|dont)\b|hata dein|kam kar|mat bhej|نہیں/.test(q))return bot(s,'Please use the draft quantity controls or remove an item from the order summary. I will recalculate the bill.');
 s.pending=split(raw).map(t=>parse(s,t));
 touch(s);return advance(s);
}
function propose(s,items){
 if(s.pending.length||!Array.isArray(items)||items.length<1||items.length>12)return bot(s,'Please clarify your existing request or type the order again.');
 const valid=items.every(i=>i&&get(s,i.id)&&Number.isInteger(i.qty)&&i.qty>0&&i.qty<=1000&&['carton','unit'].includes(i.unit));
 if(!valid)return bot(s,'I could not safely interpret all items. Please specify products, quantities and cartons or packets.');
 for(const i of items)upsert(s,{id:i.id,qty:i.qty,unit:i.unit});
 return draftResponse(s,'Here is my interpretation. Check each product and quantity before confirming.');
}
function action(s,a,echo=true){
 if(a.type==='history')return view(s);
 if(a.version!==s.version)return bot(s,'This option belongs to an earlier draft. Use the current order summary.');
 if(a.type==='confirm'){
  if(!s.draft.length&&s.lastConfirmed)return bot(s,'That order was already confirmed. No additional stock was reserved.');
  const d=summary(s);
  if(!d.ready)return bot(s,'The order needs a complete, in-stock draft before confirmation.');
  const order={id:'OS-'+(1001+s.orders.length),date:pdate(),createdAt:stamp(),status:'Confirmed',lines:clone(d.lines),total:d.total};
  for(const l of d.lines)get(s,l.id).stock-=l.qty*multiplier(get(s,l.id),l.unit);
  s.orders.unshift(order);s.draft=[];s.pending=[];s.version++;s.lastConfirmed=order.id;
  if(echo)user(s,'Confirm order');
  return bot(s,'Order '+order.id+' confirmed. Total Rs. '+money(order.total)+'. Stock has been reserved. Your invoice is ready.',[{label:'Download invoice',type:'invoice',id:order.id},{label:'Order history',type:'history'}]);
 }
 if(a.type==='cancel'){clear(s);if(echo)user(s,'Cancel draft');return bot(s,'Draft cancelled. No stock was reserved.');}
 if(a.type==='add'||a.type==='adjust'||a.type==='remove'){
  const valid=get(s,a.id)&&['carton','unit'].includes(a.unit);if(!valid)return bot(s,'Please select a valid product.');
  if(a.type==='remove'){s.draft=s.draft.filter(i=>i.id!==a.id||i.unit!==a.unit);touch(s);}
  else if(Number.isInteger(a.qty)&&a.qty>0&&a.qty<=1000){upsert(s,{id:a.id,unit:a.unit,qty:a.qty},a.type==='adjust');}
  else return bot(s,'Enter a whole quantity from 1 to 1,000.');
  return draftResponse(s);
 }
 const p=s.pending[0];if(!p)return bot(s,'There is no item awaiting clarification.');
 if(a.type==='pick'&&p.candidates.includes(a.id))p.id=a.id;
 else if(a.type==='unit'&&['carton','unit'].includes(a.unit))p.unit=a.unit;
 else if(a.type==='skip')s.pending.shift();
 else return bot(s,'Please select a current clarification option.');
 touch(s);return advance(s);
}
function intro(s){return bot(s,'Assalamualaikum! I’m your ordering assistant. Send your order in English, Roman Urdu or Urdu, or ask about prices and stock. I’ll prepare a draft for your approval.')}
return {createState,view,summary,handleText,action,propose,intro,money,normalize,matches,parse,split,bot,user};
});
