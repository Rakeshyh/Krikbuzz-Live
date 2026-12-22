'use strict';
const $ = id => document.getElementById(id);
const all = sel => [...document.querySelectorAll(sel)];
const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths = {
 radio:'M8 7a7 7 0 0 0 0 10m8-10a7 7 0 0 1 0 10M5 4a11 11 0 0 0 0 16M19 4a11 11 0 0 1 0 16M14.3 12a2.3 2.3 0 1 1-4.6 0 2.3 2.3 0 1 1 4.6 0',
 target:'M21 12a9 9 0 1 1-9-9m5 9a5 5 0 1 1-5-5m0 5 6-6m-1 1V4l4-3v3h2l-3 3z',
 trophy:'M7 3h10v6a5 5 0 0 1-10 0zM7 5H3q0 7 5 7m9-7h4q0 7-5 7m-4 2v5m-4 2h8M9 21q3-1 3-3 0 2 3 3',
 bell:'M18 9a6 6 0 0 0-12 0q0 5-3 8h18q-3-3-3-8M10 20q2 3 4 0M12 2V1',
 share:'M8 11l8-5M8 13l8 5M8 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0M22 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0M22 19a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
 pulse:'M2 12h5l3-9 4 18 3-9h5',
 list:'M5 3h14a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1M8 8h8m-8 4h8m-8 4h5',
 bar:'M4 20V10m7 10V4m7 16v-7',
 chat:'M21 11a9 9 0 0 1-13 8l-6 2 2-6a9 9 0 1 1 17-4M8 10h8m-8 4h5',
 down:'m6 9 6 6 6-6',help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2q-2 1-2 3m0 3v.1',
 lock:'M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3m-4 5v2',
 spark:'M10 3q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9M19 2v6m-3-3h6m-2 11v5m-2.5-2.5h5',
 mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 10v2a7 7 0 0 0 14 0v-2m-7 9v3',
 send:'m21 3-7 18-4-8-8-4zM10 13 21 3',
 close:'M6 6l12 12M6 18 18 6',check:'m4 12 5 5L20 6',
 bat:'m3 16 10-10 5 5-10 10H6l-3-3zM15 8l6-6m-4 18a2.5 2.5 0 1 0 0-5 2.5 2.5 0 1 0 0 5',
 ball:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M5 5q12 4 14 14M3 8q9 3 13 13'
};
function icon(name,size=19){
 return '<svg aria-hidden="true" viewBox="0 0 24 24" width="'+size+'" height="'+size+'" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="'+(name==='bar'?3:1.85)+'"><path d="'+paths[name]+'"/></svg>';
}
all('[data-i]').forEach(el=>el.outerHTML=icon(el.dataset.i,el.closest('h2')?23:el.dataset.i==='down'?15:el.dataset.i==='bell'?22:19));

function read(key, fallback, storage=localStorage) {
 try{return JSON.parse(storage.getItem(key))??fallback}catch{return fallback}
}
function save(key,value,storage=localStorage){
 try{storage.setItem(key,JSON.stringify(value))}catch{}
}
let auth=read('kb-user',null,sessionStorage);
let match, windowPick, balls=[], summaries=[], chat=[], board=[], mine=[], ai='local';
let view='live', selected=null, loadingPick=false, shown=12, mode='', timer, lastTime;
let socket, reconnect, tries=0, cursor=0, linked=false, ready=false, generation=0;
let alerts=read('kb-alerts',false);
const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
$('voice').hidden=!Speech;
const current=()=>match.cards[match.innings-1];
const same=(a,b)=>a && b && a.game===b.game && a.innings===b.innings && a.over===b.over;
const empty=txt=>'<div class="empty">'+txt+'</div>';
const timeText=ts=>new Date(ts).toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit',second:'2-digit'});
const fmtOvers=n=>Math.floor(n/6)+'.'+n%6;
function toast(msg){
 clearTimeout(timer);$('toast').hidden=false;$('toast').textContent=msg;
 timer=setTimeout(()=>$('toast').hidden=true,3800);
}
async function api(path,data){
 const opts={headers:{},signal:AbortSignal.timeout(10000)};
 if(auth)opts.headers.Authorization='Bearer '+auth.token;
 if(data!==undefined){opts.method='POST';opts.headers['Content-Type']='application/json';opts.body=JSON.stringify(data)}
 let r;
 try{r=await fetch('/api/'+path,opts)}catch{throw Error('Connection lost. Please try again.')}
 const result=await r.json().catch(()=>({}));
 if(!r.ok){
  if(r.status===401 && !path.startsWith('auth/'))setAuth(null);
  throw Error(result.error||'The server could not finish this request.');
 }
 return result;
}
const get=path=>api('matches/demo/'+path);
const post=(path,data)=>api('matches/demo/'+path,data);
function setAuth(next){
 auth=next;mine=[];save('kb-user',auth,sessionStorage);
 $('account').textContent=auth?auth.user.name.split(' ')[0]:'Sign in';
 if(match)renderPick();
}
function status(value){
 linked=value==='Live';
 $('status').textContent=value;
 $('status').className='live'+(linked?'':' wait');
 $('notice').hidden=linked||!match;
 if(!linked && match)$('notice').innerHTML='Last score saved at '+new Date(lastTime).toLocaleString('en-IN')+'. Waiting for live updates. <button class="link" data-action="retry">Reconnect</button>';
}
function renderScore(){
 const c=current();
 for(const t of match.cards){
  const here=t===c && !t.closed;
  $('bat'+t.team).innerHTML=here?icon('bat',17):'';
  const count='<small>('+t.overs+')</small>';
  const score='<span>'+t.runs+'/'+t.wickets+'</span>';
  $(t.team).innerHTML=t.team==='India' && match.innings===1?'<span class="yet">Yet to bat</span>':(t.team==='India'?score+count:count+score);
 }
 const left=120-c.legal;
 let eq=match.result|| (match.innings===2?'India need '+(match.target-c.runs)+' runs from '+left+' balls':c.closed?'India need '+match.target+' runs to win':'Australia batting first');
 $('equation').textContent=eq;
 $('rates').innerHTML='<span>CRR <b>'+c.runRate.toFixed(2)+'</b></span>'+
  (match.innings===2&&!match.result?'<span>RRR <b>'+((match.target-c.runs)*6/left).toFixed(2)+'</b></span>':'')+
  (match.target?'<span>Target <b>'+match.target+'</b></span>':'<span>Overs <b>20</b></span>');
 $('seq').textContent='Game '+match.game+' · Ball #'+match.seq;
}
function chip(value){
 const cls=({'4':'four','6':'six',W:'out',Nb:'extra',Wd:'extra','':'pending'})[value]||'';
 const label=({W:'Wicket',Wd:'Wide',Nb:'No-ball','':'To come'})[value]||value+' runs';
 return '<span class="chip '+cls+'" aria-label="'+label+'">'+value+'</span>';
}
function renderPlayers(){
 const c=current(),last=balls.at(-1);
 const striker=c.batters[c.striker], other=c.batters[c.partner];
 const bowler=c.bowlers.find(x=>x.name===last?.bowler)||c.bowlers[0];
 const player=b=>'<div class="player"><span>'+esc(b.name)+(b===striker&&!c.closed?'<b class="star">*</b>':'')+'</span><span>'+b.runs+' <small>('+b.balls+')</small></span></div>';
 $('players').innerHTML='<div><h3>'+icon('bat',17)+'Batting</h3>'+player(striker)+player(other)+'</div>'+
 '<div><h3>'+icon('ball',17)+'Bowling</h3><div class="player"><span>'+esc(bowler.name)+'</span><span>'+bowler.wickets+'–'+bowler.runs+' <small>('+fmtOvers(bowler.legal)+')</small></span></div>'+
 '<p class="sub economy">Economy &nbsp;'+(bowler.legal?(bowler.runs*6/bowler.legal).toFixed(2):'—')+'</p></div>';
 const over=balls.filter(b=>same(b,last));
 const legal=over.filter(b=>b.legal).length;
 $('over').innerHTML='<strong>'+(last?.overEnd?'Last over':'This over')+'</strong>'+over.map(b=>chip(b.outcome)).join('')+
  chip('').repeat(Math.max(0,6-legal))+'<span class="overTotal">'+(last?.overRuns||0)+' runs</span>';
}
function renderFeed(){
 const filter=$('filter').value;
 const filtered=balls.filter(b=>filter==='all'||(filter==='wickets'?b.wicket:['4','6'].includes(b.outcome))).reverse();
 $('balls').innerHTML=filtered.slice(0,shown).map((b,i)=>(i>0 && filtered[i-1].innings!==b.innings?'<h3 class="inningsDivider">'+esc(b.team)+' innings</h3>':'')+'<article class="ballrow"><small>'+b.ball+'</small>'+chip(b.outcome)+
 '<div><h3>'+esc(b.bowler)+' to '+esc(b.batter)+(b.source==='model'?'<span class="tag">✦ AI</span>':b.source==='model_cache'?'<span class="tag">AI template</span>':'')+'</h3><p>'+esc(b.commentary)+'</p></div></article>').join('')||empty('No matching deliveries in the current feed.');
 $('earlier').hidden=filtered.length<=shown;
}
function renderCard(){
 const open=all('#card details[open]').map(x=>x.dataset.inn), first=!$('card').children.length;
 $('card').innerHTML='<h2>Scorecard</h2>'+match.cards.slice(0,match.innings).reverse().map(c=>{
  const inn=match.cards.indexOf(c)+1;
  const s=summaries.find(x=>x.innings===inn);
  const batting=c.batters.filter((b,i)=>b.balls||i===c.striker||i===c.partner);
  return '<details data-inn="'+inn+'" '+((first&&inn===match.innings)||open.includes(String(inn))?'open':'')+'><summary>'+c.team+' · '+c.runs+'/'+c.wickets+' ('+c.overs+')</summary>'+
  (s?'<div class="matchsummary"><h3>'+icon('spark')+(s.source==='model'?'AI highlights':'Innings highlights')+'</h3><ul>'+s.highlights.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul></div>':'')+
  '<table><thead><tr><th>Batting</th><th>R</th><th>B</th><th>4s</th><th>6s</th><th>SR</th></tr></thead><tbody>'+
  batting.map(b=>'<tr><td>'+esc(b.name)+'<small>'+(b.out?'b '+esc(b.by):'not out')+'</small></td><td><b>'+b.runs+'</b></td><td>'+b.balls+'</td><td>'+b.fours+'</td><td>'+b.sixes+'</td><td>'+(b.balls?(100*b.runs/b.balls).toFixed(1):'—')+'</td></tr>').join('')+
  '</tbody></table><p class="sub">Extras '+c.extras+' · Run rate '+c.runRate.toFixed(2)+'</p>'+
  '<table><thead><tr><th>Bowling</th><th>O</th><th>R</th><th>W</th><th>Econ</th></tr></thead><tbody>'+
  c.bowlers.filter(b=>b.runs||b.legal).map(b=>'<tr><td>'+esc(b.name)+'</td><td>'+fmtOvers(b.legal)+'</td><td>'+b.runs+'</td><td>'+b.wickets+'</td><td>'+(b.legal?(b.runs*6/b.legal).toFixed(2):'—')+'</td></tr>').join('')+
  '</tbody></table></details>';
 }).join('');
}
function renderStats(){
 $('stats').innerHTML='<h2>Runs per over</h2>'+match.cards.slice(0,match.innings).reverse().map(c=>{
  const values=c.oversList.concat(c.started?[c.overRuns]:[]);
  return '<h3>'+c.team+'</h3><p class="sub">'+c.batters.reduce((s,b)=>s+b.fours,0)+' fours · '+c.batters.reduce((s,b)=>s+b.sixes,0)+' sixes · '+c.extras+' extras</p>'+
  '<div class="plot">'+values.map((n,i)=>'<div aria-label="Over '+(i+1)+', '+n+' runs">'+n+'<i style="height:'+Math.round(103*n/Math.max(10,...values))+'px"></i>'+(i+1)+'</div>').join('')+'</div>';
 }).join('')+'<p class="sub">Over numbers are shown below each bar. The current over updates on every ball.</p>';
}
function renderPick(){
 const saved=mine.find(p=>same(windowPick,p));
 const label=windowPick.innings===1?'Australia':'India';
 $('question').innerHTML='How many runs in <b>over '+windowPick.over+'</b>?'+(windowPick.innings!==match.innings||windowPick.game!==match.game?' · '+label:'');
 all('[data-pick]').forEach(b=>{
  b.setAttribute('aria-pressed',String(b.dataset.pick===(saved?.bucket||selected)));
  b.disabled=!!saved||loadingPick;
 });
 $('lock').innerHTML=icon(saved?'check':'lock',17)+(saved?'Prediction locked':loadingPick?'Saving…':'Lock prediction');
 $('lock').classList.toggle('locked',!!saved);$('lock').disabled=!!saved||loadingPick;
 const last=mine.find(p=>p.points!==null || p.void);
 $('pickResult').textContent=last?'Over '+last.over+(last.void?' ended early. Pick void.':' · '+last.actual+' runs · +'+last.points+' pts'):'';
}
async function myPicks(){
 if(!auth)return;
 const token=auth.token;
 try{
  const result=await get('predictions');
  if(auth?.token!==token)return;
  mine=result.predictions;renderPick();
  if(mode==='predictions'&&$('modal').open)showHistory();
 }catch(e){toast(e.message)}
}
function ranking(rows){
 return rows.map((r,i)=>'<div class="leader"><span class="rank">'+(i+1)+'</span><span class="avatar">'+esc(r.name[0].toUpperCase())+'</span><b>'+esc(r.name)+'</b><span>'+r.points+' pts</span></div>').join('')||empty('The first scored prediction will appear here.');
}
function renderBoard(){
 $('leaders').innerHTML=ranking(board.slice(0,4));
 if(mode==='board'&&$('modal').open)$('content').innerHTML=ranking(board);
}
function renderChat(){
 const box=$('messages'),follow=box.scrollHeight-box.scrollTop-box.clientHeight<75;
 box.innerHTML=chat.map(m=>'<div class="msg"><span class="avatar">'+esc(m.name[0].toUpperCase())+'</span><div><b>'+esc(m.name)+'</b><small>'+timeText(m.timestamp)+'</small><p>'+esc(m.text)+'</p></div></div>').join('')||empty('No messages yet. Start the conversation.');
 if(follow)box.scrollTop=box.scrollHeight;
}
function render(){
 if(!match)return;
 renderScore();renderPick();
 if(view==='live'){renderPlayers();renderFeed()}
 if(view==='card')renderCard();
 if(view==='stats')renderStats();
 $('aiMode').textContent=({local:'Scorecard mode · Local answers',unavailable:'Model unavailable · Local answers',waiting:'Model configured · Connecting…',connected:'AI assisted · Verified match stats'})[ai];
 $('loading').hidden=true;$('layout').hidden=false;
}
function changeTab(tab){
 view=tab;$('layout').dataset.view=tab;
 all('[data-tab]').forEach(b=>{b.setAttribute('aria-pressed',String(b.dataset.tab===tab));$(b.dataset.tab).hidden=b.dataset.tab!==tab});
 if(tab==='chat'){$('unread').hidden=true;renderChat();$('messages').scrollTop=$('messages').scrollHeight}
 if(tab==='card')$('card').innerHTML='';
 render();
}

function cache(){
 save('kb-score',{match,window:windowPick,summaries,balls:balls.slice(-360),lastTime});
}
function updateState(data){
 const prev=windowPick;
 match=data.match;windowPick=data.window;summaries=data.summaries;
 if(!same(prev,windowPick))selected=null;
 if(match.seq===cursor){
  lastTime=balls.at(-1)?.timestamp||Date.now();cache();
 }
 render();
}
function notifyWicket(ball){
 if(!alerts || !('Notification' in window) || Notification.permission!=='granted')return;
 const opts={body:ball.bowler+' bowls '+ball.batter+' · '+ball.team+' '+ball.total+'/'+ball.wickets,icon:'/icon-192.png',tag:'wicket-'+ball.seq};
 if('serviceWorker' in navigator)navigator.serviceWorker.ready.then(reg=>reg.showNotification('Wicket!',opts)).catch(()=>{});
 else try{new Notification('Wicket!',opts)}catch{}
}
function receive(data){
 switch(data.type){
  case 'ball':
   if(data.seq<=cursor)break;
   if(data.seq!==cursor+1){socket.close();return}
   cursor=data.seq;
   if(balls.at(-1)?.game!==data.game)balls=[];
   balls.push(data);balls=balls.slice(-360);
   if(data.wicket && ready)notifyWicket(data);
   if(ready&&(data.overEnd||data.inningsEnd))myPicks();
   break;
  case 'state':
   if(data.match.seq>cursor){socket.close();return}
   if(data.match.seq===cursor)updateState(data);
   break;
  case 'sync':
   chat=data.chat;board=data.leaderboard;renderBoard();renderChat();
   ai=data.ai||ai;ready=true;tries=0;status('Live');render();myPicks();break;
  case 'commentary':{
   const b=balls.find(x=>x.seq===data.seq);
   if(b){b.commentary=data.commentary;b.source=data.source||'model';if(b.source==='model')ai='connected';render();cache()}
   break;
  }
  case 'summary':
   if(data.game===match.game){
    summaries=summaries.filter(s=>s.innings!==data.innings).concat(data);cache();
    if(view==='card')renderCard();
   }break;
  case 'leaderboard':board=data.leaderboard;renderBoard();break;
  case 'chat':
   if(!chat.some(m=>m.id===data.id)){
    chat=chat.concat(data).slice(-50);renderChat();
    if(view!=='chat')$('unread').hidden=false;
   }break;
 }
}
function retry(){
 clearTimeout(reconnect);ready=false;
 status(navigator.onLine?'Reconnecting':'Offline');
 reconnect=setTimeout(()=>match?connect():bootstrap(),Math.min(10000,600*2**Math.min(tries++,5))+Math.random()*250);
}
function connect(){
 const currentGen=++generation;
 if(tries>=5 && tries%5===0){
  // A replaced demo database may have reset to an earlier cursor.
  api('matches').then(data=>{
   if(currentGen===generation && data.matches[0].seq<cursor)bootstrap();
  }).catch(()=>{});
 }
 clearTimeout(reconnect);socket?.close();ready=false;
 const url=new URL('/ws',location.href);url.protocol=location.protocol==='https:'?'wss:':'ws:';
 url.search=new URLSearchParams({matchId:'demo',since:cursor,details:1});
 const ws=socket=new WebSocket(url);
 ws.onmessage=e=>{if(currentGen===generation)receive(JSON.parse(e.data))};
 ws.onclose=()=>{if(currentGen===generation)retry()};
 ws.onerror=()=>ws.close();
}
async function bootstrap(){
 const id=++generation;clearTimeout(reconnect);socket?.close();
 try{
  const data=await get('state');if(id!==generation)return;
  cursor=data.match.seq;balls=data.balls;chat=data.chat;board=data.leaderboard;ai=data.ai;
  updateState(data);renderChat();renderBoard();status('Connecting');connect();
 }catch(e){
  if(id!==generation)return;
  if(!match){
   $('loading').hidden=true;$('equation').textContent='Match unavailable';
   $('notice').innerHTML='Could not load the match. <button class="link" data-action="retry">Try again</button>';$('notice').hidden=false;
  }
  retry();if(!match)$('notice').hidden=false;
 }
}
function modal(title,body,key){
 mode=key;$('modalTitle').textContent=title;$('content').innerHTML=body;
 if(!$('modal').open)$('modal').showModal();
}
function showAuth(signup=false){
 modal(signup?'Create your account':'Sign in to Krikbuzz',
 '<form id="authForm">'+(signup?'<label>Name<input name="name" maxlength="40" autocomplete="name" required></label>':'')+
 '<label>Email<input type="email" name="email" autocomplete="email" required></label>'+
 '<label>Password<input type="password" name="password" autocomplete="'+(signup?'new-password':'current-password')+'" minlength="8" maxlength="128" placeholder="At least 8 characters" required></label>'+
 '<p role="alert" class="error" id="authError"></p><button class="primary wide">'+(signup?'Create account':'Sign in')+'</button></form>'+
 '<button class="link" data-action="'+(signup?'login':'signup')+'">'+(signup?'Already registered? Sign in':'New here? Create an account')+'</button>','auth');
 $('authForm').onsubmit=async e=>{
  e.preventDefault();const form=e.target,button=form.querySelector('button');button.disabled=true;
  try{
   const data=await api('auth/'+(signup?'signup':'login'),Object.fromEntries(new FormData(form)));
   setAuth(data);$('modal').close();await myPicks();
   toast('Signed in as '+data.user.name+'.');
  }catch(e){if($('authError'))$('authError').textContent=e.message}
  finally{button.disabled=false}
 };
}
function showHistory(){
 const body=mine.map(p=>'<div class="pickrow"><div><b>Over '+p.over+'</b><div class="sub">Game '+p.game+' · '+(p.innings===1?'AUS':'IND')+'</div></div><strong>'+esc(p.bucket)+' runs</strong><span>'+(p.void?'Void':p.points===null?'Locked':p.actual+' runs · +'+p.points)+'</span></div>').join('');
 modal('My predictions', (body||empty('No predictions yet. Choose a runs range before the next over.'))+'<button data-action="pickJump" class="primary wide">Predict the next over</button>','predictions');
}
async function submitPick(){
 if(!selected){toast('Select a runs range first.');all('[data-pick]')[0].focus();return}
 if(!auth)return showAuth(true);
 if(!linked)return toast('Wait for the live connection.');
 const data={...windowPick,bucket:selected};loadingPick=true;renderPick();
 try{
  const result=await post('predictions',data);
  mine.unshift(result);
  toast('Locked for over '+result.over+' · '+result.bucket+' runs');
 }catch(e){toast(e.message);await myPicks()}
 finally{loadingPick=false;renderPick()}
}
async function ask(q){
 const answer=$('answer');answer.hidden=false;answer.textContent='Checking the scorecard…';
 const controls=all('.ask button');controls.forEach(b=>b.disabled=true);
 try{
  const data=await post('ask',{question:q});
  answer.innerHTML='<b>'+esc(q)+'</b><p>'+esc(data.answer)+'</p><small>As of ball #'+data.seq+(data.source==='model'?' · AI assisted':'')+'</small>';
  $('askText').value='';
 }catch(e){answer.textContent=e.message}
 finally{controls.forEach(b=>b.disabled=false)}
}
function listen(){
 const speech=new Speech();speech.lang='en-IN';speech.interimResults=false;
 speech.onresult=e=>{$('askText').value=e.results[0][0].transcript;ask($('askText').value)};
 speech.onerror=()=>toast('Voice input unavailable. Type your question instead.');
 speech.onend=()=>{$('voice').disabled=false;$('askText').placeholder='Ask a question…'};
 try{speech.start();$('voice').disabled=true;$('askText').placeholder='Listening…'}catch{toast('Voice input unavailable.')}
}
function alertSettings(){
 modal('Wicket alerts','<p>Receive a browser notification when a wicket falls while this match is open and connected.</p>'+
 '<button class="primary wide" data-action="toggleAlerts">'+(alerts?'Turn off alerts':'Enable alerts')+'</button>','alerts');
}
function updateBell(){
 $('bell').classList.toggle('on',alerts);$('bell').setAttribute('aria-pressed',String(alerts));save('kb-alerts',alerts);
}
async function action(key){
 switch(key){
  case 'home':changeTab('live');window.scrollTo({top:0});break;
  case 'retry':tries=0;if(match)connect();else bootstrap();break;
  case 'account':if(auth)modal('Your account','<p><b>'+esc(auth.user.name)+'</b><br>'+esc(auth.user.email)+'</p><button class="outline wide" data-action="logout">Sign out</button>','account');else showAuth();break;
  case 'login':showAuth();break;
  case 'signup':showAuth(true);break;
  case 'logout':try{await api('auth/logout',{})}catch{toast('Signed out locally.')}setAuth(null);$('modal').close();break;
  case 'close':$('modal').close();break;
  case 'board':modal('Leaderboard',ranking(board),'board');break;
  case 'predictions':if(!auth)showAuth();else{showHistory();myPicks()}break;
  case 'pickJump':$('modal').close();$('predict').scrollIntoView({block:'center'});break;
  case 'rules':modal('How scoring works','<ul><li>Choose one range for the next over. Your pick is final once submitted.</li><li>Earn 10 points for the exact range, 3 for an adjacent range and 0 otherwise.</li><li>Wides and no-balls count towards runs. The first delivery locks the over.</li><li>Unfinished overs are void. Points carry across demo games.</li></ul>','rules');break;
  case 'lock':await submitPick();break;
  case 'earlier':shown+=12;renderFeed();break;
  case 'voice':listen();break;
  case 'alerts':alertSettings();break;
  case 'toggleAlerts':
   $('modal').close();
   if(alerts)alerts=false;
   else if('Notification' in window&&await Notification.requestPermission()==='granted')alerts=true;
   else toast('Notifications are unavailable or blocked on this browser.');
   updateBell();break;
  case 'share':
   if(navigator.share){await navigator.share({title:document.title,url:location.href})}
   else{try{await navigator.clipboard.writeText(location.href);toast('Match link copied.')}catch{modal('Share this match','<p>'+esc(location.href)+'</p>','share')}}break;
 }
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b||b.disabled)return;
 const d=b.dataset;
 if(d.action)action(d.action).catch(err=>{if(err.name!=='AbortError')toast(err.message)});
 if(d.tab)changeTab(d.tab);
 if(d.pick){selected=d.pick;renderPick()}
 if(d.q)ask(d.q);
});
$('filter').onchange=()=>{shown=12;renderFeed()};
$('askForm').onsubmit=e=>{e.preventDefault();if($('askText').value.trim())ask($('askText').value.trim())};
$('chatForm').onsubmit=async e=>{
 e.preventDefault();if(!auth)return showAuth(true);
 const button=e.target.querySelector('button');button.disabled=true;
 try{const item=await post('chat',{text:$('chatText').value});receive({...item,type:'chat'});$('chatText').value='';$('messages').scrollTop=$('messages').scrollHeight}
 catch(e){toast(e.message)}finally{button.disabled=false}
};
window.addEventListener('online',()=>{tries=0;match?connect():bootstrap()});
window.addEventListener('offline',()=>{socket?.close();status('Offline')});
window.addEventListener('pageshow',e=>{if(e.persisted)connect()});
setAuth(auth);updateBell();
const cached=read('kb-score',null);
if(cached){
 balls=cached.balls;cursor=cached.match.seq;lastTime=cached.lastTime;
 updateState(cached);status(navigator.onLine?'Connecting':'Offline');
}
if(cached)connect();else bootstrap();
if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
