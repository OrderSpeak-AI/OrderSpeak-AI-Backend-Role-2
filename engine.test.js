const {test}=require('node:test'),assert=require('node:assert/strict'),E=require('./engine');
const start=()=>E.createState(),msg=(s,t)=>E.handleText(s,t),act=(s,type,extra={})=>E.action(s,{type,version:s.version,...extra});
test('mixed language and oil clarification preserve remaining items',()=>{let s=start();let r=msg(s,'2 cartons Dalda oil aur 5 packets cheeni');assert.equal(r.pending.length,2);assert.equal(r.draft.ready,false);r=act(s,'pick',{id:'D001'});assert.equal(r.draft.total,7870);assert.equal(r.draft.ready,true)});
test('stock checked in single units and shortage requires approval',()=>{let s=start(),r=msg(s,'10 cartons Pepsi 1.5L bhej dein');assert.equal(r.draft.lines[0].short,true);assert.equal(r.draft.ready,false);act(s,'confirm');assert.equal(s.orders.length,1);r=act(s,'adjust',{id:'P001',qty:6,unit:'carton'});assert.equal(r.draft.ready,true);act(s,'confirm');assert.equal(s.catalog.find(p=>p.id==='P001').stock,0)});
test('repeat copies sample and doubles oil only',()=>{let s=start(),old=JSON.stringify(s.orders[0]);let r=msg(s,'Pichlay haftay wala order bhej dein, bas oil double kar dein');assert.equal(r.draft.lines.find(l=>l.id==='D001').qty,4);assert.equal(r.draft.lines.find(l=>l.id==='S001').qty,10);assert.equal(JSON.stringify(s.orders[0]),old);assert.equal(r.draft.total,17780)});
test('confirm idempotency and stock deducted exactly once',()=>{let s=start();msg(s,'2 cartons Dalda cooking oil 1L');const v=s.version;act(s,'confirm');let saved=s.orders[0];assert.equal(saved.total,7020);E.action(s,{type:'confirm',version:v});msg(s,'confirm');assert.equal(s.orders.length,2);assert.equal(s.catalog[0].stock,60)});
test('cancel leaves stock and history unchanged',()=>{let s=start();msg(s,'2 cartons Dalda cooking oil 1L');act(s,'cancel');assert.equal(s.catalog[0].stock,72);assert.equal(s.orders.length,1);assert.equal(s.draft.length,0)});
test('unknown products block confirmation until explicitly skipped',()=>{let s=start(),r=msg(s,'5 packets sugar aur 2 cartons XYZ');assert.equal(r.draft.ready,false);assert.equal(r.pending.length,1);r=act(s,'skip');assert.equal(r.draft.total,850);assert.equal(r.draft.ready,true)});
test('missing unit must be clarified',()=>{let s=start(),r=msg(s,'2 Dalda cooking oil 1L');assert.equal(r.draft.ready,false);r=act(s,'unit',{unit:'carton'});assert.equal(r.draft.total,7020)});
test('size ambiguity is clarified',()=>{let s=start(),r=msg(s,'2 cartons Pepsi');assert.equal(r.pending[0].candidates.length,2);r=act(s,'pick',{id:'P002'});assert.equal(r.draft.lines[0].id,'P002')});
test('mixed units combined for stock checks',()=>{let s=start();act(s,'add',{id:'D002',unit:'carton',qty:3});let r=act(s,'add',{id:'D002',unit:'unit',qty:1});assert.equal(r.draft.ready,false);assert.equal(r.draft.lines[0].required,19)});
test('an invalid model proposal is rejected without mutation',()=>{let s=start();E.propose(s,[{id:'fake',qty:2,unit:'carton'}]);assert.equal(s.draft.length,0)});
test('price queries do not create an order',()=>{let s=start(),r=msg(s,'Aaj Dalda oil ka kya rate hai?');assert.match(r.messages.at(-1).text,/3,510/);assert.equal(r.draft.lines.length,0)});
test('Urdu text with integer quantity',()=>{let s=start(),r=msg(s,'5 پیکٹ چینی');assert.equal(r.draft.total,850)});
test('stale actions cannot alter the latest draft',()=>{let s=start();msg(s,'2 cartons Pepsi 500ml');const v=s.version;act(s,'adjust',{id:'P002',qty:1,unit:'carton'});E.action(s,{type:'confirm',version:v});assert.equal(s.orders.length,1)});


test('Urdu voice transcript extracts two items and keeps oil variant clarification',()=>{
 let s=start();
 let r=msg(s,'مجھے دو کٹن ڈالٹا ویل اور پاچ پکٹ چینی چاہئے');
 assert.equal(r.pending.length,2);
 assert.deepEqual(r.pending[0].candidates,['D001','D002']);
 assert.equal(r.pending[0].qty,2);
 assert.equal(r.pending[0].unit,'carton');
 assert.equal(r.pending[1].candidates[0],'S001');
 assert.equal(r.pending[1].qty,5);
 assert.equal(r.pending[1].unit,'unit');
 r=act(s,'pick',{id:'D001'});
 assert.equal(r.draft.total,7870);
 assert.equal(r.draft.lines.length,2);
 assert.equal(r.draft.ready,true);
});
