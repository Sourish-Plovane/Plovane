/*
Input: Whiteboard actions and server project state
Output: Updated canvas, panels, and command results
Processing: Loads and renders board data and sends user actions to the server
Changed by: Aarav
Date: 2026-11-14
*/

(() => {
  const API_ORIGIN = window.PLOVANE_API_ORIGIN || (window.location.pathname.startsWith('/whiteboard') ? window.location.origin : 'http://127.0.0.1:8700');
  const API = `${API_ORIGIN}/api/v1/whiteboard`;
  const BOARD_CACHE_KEY = `plovane-whiteboard-cache:${API}`;
  // The server writes the person's token into this page; every API call sends it.
  let TOKEN = document.querySelector('meta[name="plovane-token"]')?.content || window.PLOVANE_TOKEN || '';
  const $ = (s, r = document) => r.querySelector(s);
  // Never the still copy of the old level drawn during a zoom (ghostWorld keeps its #blocks id: lod.css, sections.css and
  // whiteboard.css style cards through #blocks, so without it the copy would redraw differently mid-blend).
  const $$ = (s, r = document) => [...r.querySelectorAll(s)].filter(e => !e.closest('.wb-ghost'));
  document.body.append($('#autocomplete'));
  // Whiteboards (#72): every .plo file in the project is one. The page always opens on the main one,
  // whiteboard.plo; the arrow beside its tab shows the others.
  const MAIN_BOARD='whiteboard.plo',FILE_EXPLORER='whiteboards/files.plo';
  const tabs={all:[MAIN_BOARD],active:MAIN_BOARD,expanded:false};
  /**
   * Input: key (string), fallback (any)
   * Output: any
   * Processing: Read one saved setting; a missing or damaged value gives the fallback, so bad storage never stops the page.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function store(key,fallback){try{return JSON.parse(localStorage.getItem(key))??fallback}catch(_){return fallback}}
  // The tab open last (a shared board you joined included) opens again after a reload; loadBoards falls back to the main one if it is gone.
  const ACTIVE_TAB_KEY=`plovane-active-board:${API}`;try{const last=localStorage.getItem(ACTIVE_TAB_KEY);if(last&&last!==MAIN_BOARD&&/\.plo$/.test(last)){tabs.active=last;tabs.all.push(last)}}catch(_){}
  const SHARED_PREFIX='shared/';  // boards joined from an invite (collab.py join) live under shared/
  const state = { data:null, commands:[], scale:.86, x:170, y:105, selected:null, tab:'files', online:false, lastPrompt:'', log:[], viewLevel:1, demo:false, drag:null, planning:false, runTask:null };
  const layout = { sideWidth:240, bottomHeight:190, overlap:0, sideOpen:false, bottomOpen:true, ...store('plovane-whiteboard-layout',{}), sideOpen:false };
  // The prompt panel needs room for its header, the box and its footer; older builds let a drag shut it
  // with no visible way back, so layouts saved before version 2 open it again once.
  const PROMPT_MIN=150,PROMPT_FULL=190;layout.bottomHeight=Math.max(PROMPT_MIN,layout.bottomHeight||190);layout.bottomOpen=true;layout.version=3  // the prompt is how you use Plovane: it always opens with the page
  const preferences = { gridVisible:true, gridSpacing:20, gridContrast:1, zoomSensitivity:1, panMode:'drag', codeFontSize:12, codeTheme:'auto', ...store('plovane-whiteboard-preferences',{}) };
  // The grid shows by default. A build briefly turned it off; settings saved then get it back once (Settings › Show grid).
  if(preferences.gridVersion===2){preferences.gridVisible=true;delete preferences.gridVersion}
  let spacePressed=false;
  // Live activity feed, AI runs by id, blocks to highlight after the next redraw, providers with keys.
  const activity=[];const runs={};let flashIds=new Set(),refreshTimer=null,providerList=[];
  const kinds = {agent:'🤖',service:'⚙️',server:'🖥️',external:'🌐',database:'🗄️',queue:'📬',endpoint:'🔌',folder:'📁',group:'🗂️',file:'📄',function:'🔧',class:'🧩',step:'👣',code:'💻',scan:'🔍',note:'📝',slot:'⬜'};
  const LANG_ICONS = {python:['Py','#9CC8FF'],javascript:['JS','#FFF07A'],typescript:['TS','#8EC5FF'],css:['#','#D3BCFF'],html:['<>','#FFB899'],markdown:['¶','#E4E4EA'],json:['{}','#B8F2C8'],cpp:['C+','#A9C7FF'],shell:['$','#C8F5A0'],java:['Jv','#FFC79A'],kotlin:['Kt','#D9C2FF'],swift:['Sw','#FFB3A3'],objc:['M','#B5D3FF']};
  /**
   * Input: b (object)
   * Output: string
   * Processing: A block's icon as HTML: a language badge for a code file (Py, JS, TS…), otherwise its kind's emoji.
   * Changed by: Claude Code
   * Date: 2026-11-23
   */
  function iconOf(b){if(!b)return kinds.folder;const lang=b.kind==='file'&&LANG_ICONS[b.meta?.language];return lang?`<span class="lang-icon" style="--c:${lang[1]}">${esc(lang[0])}</span>`:`<span class="kind-icon">${kinds[b.kind]||kinds.slot}</span>`}
  const sample = {
    project:'plovane/payments-api', board:{layers:{0:{number:0,name:'Agents and access',zoom_min:0,zoom_max:10,shows:['agent']},1:{number:1,name:'Services and endpoints',zoom_min:10,zoom_max:20,shows:['service','database']},2:{number:2,name:'Folders',zoom_min:20,zoom_max:40,shows:['folder']},3:{number:3,name:'Files',zoom_min:40,zoom_max:70,shows:['file']},4:{number:4,name:'English steps',zoom_min:70,zoom_max:90,shows:['function','step']},5:{number:5,name:'Code',zoom_min:90,zoom_max:100,shows:['code']}},blocks:{},arrows:{},endpoints:{},templates:{},agents:{},alerts:[],view:{}},block_styles:{},absolute:{},arrows:[]
  };
  function demoBoard(){
    const B=(id,kind,name,layer,x,y,w,h,more={})=>sample.board.blocks[id]={id,kind,name,layer,x,y,w,h,...more};
    B('test-writer','agent','Test writer',0,300,90,145,68,{meta:{mode:'read-write',path:'tests/',regions:[{x:250,y:70,w:330,h:240}]}});B('reviewer','agent','Code reviewer',0,760,110,145,68,{meta:{mode:'read',path:'src/',regions:[{x:690,y:80,w:360,h:280}]}});
    B('payments','service','Payments API',1,390,310,260,166,{status:'verified',meta:{language:'python',description:'Flask service · 4 endpoints'}});B('web-app','service','Web application',1,70,340,230,135,{status:'verified',meta:{language:'typescript'}});B('postgres','database','PostgreSQL',1,780,350,180,105,{status:'verified'});
    B('api-folder','folder','payments',2,415,620,220,154,{path:'src/payments',parent:'payments'});B('client-folder','folder','client',2,70,640,220,140,{path:'src/client',parent:'web-app'});
    B('routes-file','file','routes.py',3,420,900,205,82,{path:'src/payments/routes.py',status:'verified',parent:'api-folder',meta:{code:'from flask import Blueprint\nfrom .billing import charge_card\n\nroutes = Blueprint("payments", __name__)\n\n@routes.post("/charge")\ndef charge():\n    return charge_card(request.json)'}});B('billing-file','file','billing.py',3,680,900,205,82,{path:'src/payments/billing.py',status:'generated',parent:'api-folder'});B('client-file','file','payments.ts',3,75,920,205,82,{path:'src/client/payments.ts',parent:'client-folder',meta:{code:'export async function charge(amount: number) {\n  const res = await fetch("/charge", { method: "POST", body: JSON.stringify({ amount }) });\n  return res.json();\n}'}});
    B('charge','function','charge_card()',4,405,1150,220,90,{symbol:'charge_card',status:'verified',parent:'billing-file',meta:{summary:'Checks the payment and charges the card'}});B('retry','function','retry_payment()',4,690,1150,220,90,{symbol:'retry_payment',status:'generated',parent:'billing-file',meta:{summary:'Retries a failed charge',code:'def retry_payment(payment, times=3):\n    for attempt in range(times):\n        if charge_card(payment):\n            return True\n    return False'}});
    B('charge-code','code','charge_card · Python',5,395,1400,340,185,{status:'verified',parent:'charge',meta:{code:'def charge_card(payment):\n    if not payment.valid:\n        raise ValueError("invalid payment")\n    return stripe.charge(payment)'}});B('scan-payments','scan','Security scan',1,355,280,330,250,{status:'verified',meta:{alerts:1}});
    sample.board.arrows={'a1':{id:'a1',source:'web-app',target:'payments',type:'api',endpoint:'POST /charge',status:'built'},'a2':{id:'a2',source:'payments',target:'postgres',type:'database',status:'built'},'a3':{id:'a3',source:'client-file',target:'routes-file',type:'api',endpoint:'POST /charge',status:'built'},'a4':{id:'a4',source:'routes-file',target:'billing-file',type:'import',status:'built'},'a5':{id:'a5',source:'charge',target:'retry',type:'calls',status:'planned'}};
    sample.absolute={}; Object.values(sample.board.blocks).forEach(b=>sample.absolute[b.id]={x:b.x,y:b.y,w:b.w,h:b.h});sample.board.alerts=[{severity:'medium',message:'Payment amount is not validated before charge',block_id:'billing-file'}]; sample.board.templates={rest_api:{name:'REST API service',builtin:true}};sample.board.agents={};state.demo=true;return sample;
  }
  /**
   * Input: path (string), options (object)
   * Output: Promise<object>
   * Processing: Call the whiteboard API. A call slower than 0.4 s shows what is happening (busy pill), unless it is
   *   background work (options.quiet). Failures come back as plain sentences saying what went wrong and what to do
   *   next, never raw errors, with the server's error code on error.code, or error.lost when no answer came (it may have
   *   been done). A call refused because the server was started again (its token is new; nothing was done) is sent once
   *   more with the new token.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function request(path, options={}){const sent=TOKEN;
    const label=busyLabel(path,options),timer=label&&setTimeout(()=>busy(label,1),400);
    let response;try{response=await fetch(`${API}/${path}`,{...options,headers:{'Content-Type':'application/json','X-Plovane-Board':tabs.active,...(TOKEN?{Authorization:`Bearer ${TOKEN}`}:{}),...(options.headers||{})}})}catch(_){throw Object.assign(new Error("Can't reach the whiteboard server. Is it still running? Start it again with: plovane open"),{lost:true})}
    finally{if(timer){clearTimeout(timer);busy(label,-1)}}
    let envelope=null;try{envelope=await response.json()}catch(_){}
    if(!envelope)throw new Error(`The whiteboard server hit an unexpected problem (HTTP ${response.status}). Nothing was changed. Try again; if it keeps happening, look at the terminal running Plovane.`);
    if(envelope.error?.code==='UNAUTHENTICATED'&&!options.renewed){if(TOKEN===sent)await once('new token',renewToken);if(TOKEN!==sent)return request(path,{...options,renewed:true})}
    if(!response.ok||!envelope.ok)throw Object.assign(new Error(friendlyError(envelope.error,response.status,typedNames(options.body))),{code:envelope.error?.code||''});return envelope.data;
  }
  /**
   * Input: body (string|undefined: a request's JSON)
   * Output: string[]
   * Processing: The names a command or operation was given (what follows the command's own words, a quoted name as one), so a message about one of them can keep its capitals.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function typedNames(body){let sent={};try{sent=JSON.parse(body||'{}')||{}}catch(_){}if(sent.op)return Object.values(sent.args||{}).filter(v=>typeof v==='string');
    const text=String(sent.command||''),own=state.commands.map(c=>c.command).filter(c=>text.startsWith(c)).sort((a,b)=>b.length-a.length)[0]||(text.match(/^\/\S*/)||[''])[0];
    return [...text.slice(own.length).matchAll(/"((?:[^"\\]|\\.)*)"|(\S+)/g)].map(m=>m[2]??m[1].replace(/\\(.)/g,'$1'))}
  /**
   * Input: error (object|undefined), status (number), names (string[]: what the person typed)
   * Output: string
   * Processing: One readable sentence for an API error, with the next step for the common cases. A message that starts with a file path, a name the person typed or a block's name or id keeps that name's own capitals. A step that can't be undone or redone gets a message of its own (stuckStep).
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function friendlyError(error,status,names=[]){const code=error?.code||'',message=String(error?.message||`Request failed (${status})`);
    if(code==='INTERNAL'){const what=(message.match(/^(\/[\w ]+?) failed/)||[])[1];return `${what?what+' ':'That '}hit a bug, so nothing was changed. Try again, or undo your last step; if it keeps happening, the details are in the terminal running Plovane.`}
    if(code==='LLM_UNAVAILABLE')return `${message.replace(/\.$/,'')}. The AI is optional: summaries and line-by-line English also work for free without it.`;
    const stuck=code==='CONFLICT'&&message.match(/^\[(.*)\] changed since ([\w.]+); (undo|redo) would /);if(stuck)return stuckStep(stuck[1],stuck[2],stuck[3]);
    const first=(message.match(/^\S+/)||[''])[0].replace(/[.,:;]+$/,'');const starts=name=>!!name&&message.startsWith(name)&&!/^[\w-]/.test(message.slice(name.length));
    return /[\\/._]/.test(first)||[...names,...Object.values(state.data?.board?.blocks||{}).flatMap(b=>[b.name,b.id])].some(starts)?message:message.charAt(0).toUpperCase()+message.slice(1)}
  /**
   * Input: list (string: the server's list of quoted paths), op (string), action ('undo' | 'redo')
   * Output: string
   * Processing: Why a step can't be undone or redone: its files are not as it left them. Committing them does not help, so it says what does.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function stuckStep(list,op,action){const files=[...list.matchAll(/'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"/g)].map(m=>(m[1]??m[2]).replace(/\\(.)/g,'$1')),one=files.length<2,label=state.commands.find(c=>c.op===op)?.command||op;
    const what=one?files[0]||'a file':`${files[0]} and ${files.length-1} more file${files.length>2?'s':''}`,it=one?'it is':'they are',done=action==='undo'?'undone':'redone';
    return `Nothing was ${done}: ${what} ${one?'was':'were'} changed or deleted after ${action==='undo'?label:`${label} was undone`}, and ${action}ing that step would lose that change. ${action==='undo'?`No earlier step can be undone without it. A block you added earlier can still be taken out with /block delete.`:`Until ${it} as before, later steps can't be redone either.`}`}
  const running=new Map();
  /**
   * Input: key (string), job (() => Promise<any>), buttons (() => Element[])
   * Output: Promise<any> (the job's own result)
   * Processing: Do one thing at a time: while the job with this key runs, asking for it again only waits for the same
   *   answer, and its buttons (found again after each redraw) are switched off. A failed job can be tried again.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function once(key,job,buttons=()=>[]){const at=running.get(key);if(at)return at.answer;const mine={buttons};running.set(key,mine);
    mine.answer=(async()=>{try{return await job()}finally{running.delete(key);markRunning()}})();markRunning();return mine.answer}
  /**
   * Input: none
   * Output: void
   * Processing: Switch off the buttons of the jobs running now, and switch the others back on.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function markRunning(){const off=new Set([...running.values()].flatMap(j=>[...j.buttons()].filter(Boolean)));
    $$('[data-running]').forEach(b=>{if(off.has(b))return;b.disabled=false;b.removeAttribute('aria-busy');delete b.dataset.running});
    off.forEach(b=>{if(b.disabled)return;b.disabled=true;b.setAttribute('aria-busy','true');b.dataset.running=''})}
  const busyNow=new Map();
  /**
   * Input: path (string), options (object)
   * Output: string|null
   * Processing: What a slow call is doing, in words, or null for calls that never need a busy pill (reads and background work); the project sync
   *   (POST explorer) reads "Reading your project's files…" (the pill is hidden while the board's loading card is up).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function busyLabel(path,options){if(options.quiet)return null;if(!options.method||options.method==='GET')return path.startsWith('library')?'Loading the code library…':null;if(path==='explorer')return 'Reading your project’s files…';let body={};try{body=JSON.parse(options.body||'{}')}catch(_){}
    const text=String(body.command||body.op||'');const words=[[/^\/project import|project\.import/,'Importing your project…'],[/--provider|\bask\b|explain|\bai /,'Asking the AI…'],[/^\/summary|code\.summary/,'Writing file summaries…'],[/^\/translate|code\.translate/,'Turning code into English…'],[/^\/board make/,'Building the whiteboard…'],[/^\/frontend start/,'Starting your app…'],[/^\/(security scan|endpoint scan)/,'Scanning the code…'],[/^\/(find|search|library)|library\./,'Searching the code library (the first search loads it, about 10 s)…'],[/^\/blocks|code\.blocks|generate/,'Breaking the code into blocks…']];
    for(const [re,label] of words)if(re.test(text))return label;return 'Working…'}
  /**
   * Input: label (string), delta (number)
   * Output: void
   * Processing: Show or hide the busy pill; several slow calls at once show the newest that says what it does (a plain
   *   "Working…" only when none does: calls queued behind the project sync must not hide "Reading your project's files…").
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function busy(label,delta){busyNow.set(label,(busyNow.get(label)||0)+delta);if(busyNow.get(label)<=0)busyNow.delete(label);let pill=$('#busy');if(!pill){pill=document.createElement('div');pill.id='busy';pill.className='busy-pill';pill.setAttribute('role','status');document.body.append(pill)}
    const labels=[...busyNow.keys()],said=labels.filter(l=>l!=='Working…');pill.hidden=!labels.length;if(labels.length)pill.innerHTML=`<span class="busy-spin" aria-hidden="true"></span>${esc((said.length?said:labels).pop())}`}
  /**
   * Input: none
   * Output: void
   * Processing: Put a showing message in the browser's top layer, above any dialog, sheet or Mission Control.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function raiseToast(){const t=$('#toast');if(!t.showPopover)return;try{t.popover='manual';if(t.matches(':popover-open'))t.hidePopover();t.showPopover()}catch(_){}}
  /**
   * Input: text (string), error (boolean)
   * Output: void
   * Processing: Show a short message, kept up long enough to read: longer messages and errors stay longer.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function toast(text,error=false){const t=$('#toast');t.textContent=text;t.classList.toggle('error',error);raiseToast();t.classList.add('show');clearTimeout(toast.timer);toast.timer=setTimeout(()=>{t.classList.remove('show');toast.timer=setTimeout(()=>{try{t.hidePopover?.()}catch(_){}},220)},Math.min(error?10000:7000,(error?3500:2600)+String(text).length*(error?45:30)))}
  /**
   * Input: title (string), options ({label, value, placeholder, ok, allowEmpty, note (string | (text) => string), run ((text) => Promise<string>), leavable (boolean), undo (boolean: whether ⌘Z takes back what run does)})
   * Output: Promise<string|null>
   * Processing: Ask for one line of text in the page (the desktop app has no window.prompt); null when cancelled or empty.
   *   A note (text, or a function of what is typed) says what will happen. With run, OK runs it first: a problem it
   *   returns is shown in the dialog, which stays open with the typed text. While it runs the dialog says it cannot be
   *   stopped (and that ⌘Z undoes it, where it does), and Cancel, Escape and Back do nothing, because closing would look like it was; after LONG_WAIT ms, or
   *   from the start for work that only looks something up (leavable), it can be closed and carries on by itself.
   *   Escape is caught before the browser sees it: the button just pressed is switched off, which drops the focus to the
   *   page, and Chrome closes a dialog on repeated Escape whatever its cancel event says. An API key typed here is not sent:
   *   it goes to the secure box, and the dialog closes as if cancelled.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function askText(title,{label='',value='',placeholder='',ok='OK',allowEmpty=false,note='',run=null,leavable=false,undo=true}={}){return new Promise(done=>{const again=holdField(),box=document.createElement('dialog');let answer=null,held=false;box.className='modal ask-box';
    box.innerHTML=`<form><div class="modal-head"><h2>${esc(title)}</h2></div><div class="modal-body"><label class="settings-control">${esc(label)}<input value="${esc(value)}" placeholder="${esc(placeholder)}" aria-label="${esc(label||title)}" autocomplete="off" spellcheck="false"></label><p class="ask-note" hidden></p><p class="ask-working" role="status" hidden></p><p class="ask-error" role="alert" hidden></p><div class="modal-actions"><button type="button" class="secondary">Cancel</button><button type="submit">${esc(ok)}</button></div></div></form>`;
    const input=$('input',box),send=$('button[type=submit]',box),cancel=$('.secondary',box),hint=$('.ask-note',box),problem=$('.ask-error',box),working=$('.ask-working',box);
    const showNote=()=>{const text=typeof note==='function'?note(input.value.trim()):note;hint.textContent=text||'';hint.hidden=!text};
    const mayClose=text=>{held=false;cancel.disabled=false;cancel.textContent='Close';working.textContent=text};
    const work=on=>{held=on;send.disabled=cancel.disabled=input.readOnly=on;cancel.textContent='Cancel';working.hidden=!on;working.textContent=on?`Working… this can’t be stopped.${undo?' ⌘Z undoes it when it is done.':''}`:'';if(on&&leavable)mayClose('Working… You can close this; it carries on.');box.setAttribute('aria-busy',String(on))};
    input.addEventListener('input',()=>{problem.hidden=true;showNote()});showNote();
    cancel.onclick=()=>box.close();box.addEventListener('cancel',e=>{if(held)e.preventDefault()});const guard=e=>{if(e.key==='Escape'&&held&&$$('dialog[open]').pop()===box){e.preventDefault();e.stopImmediatePropagation()}};window.addEventListener('keydown',guard,true);
    $('form',box).onsubmit=async e=>{e.preventDefault();if(send.disabled)return;const text=input.value.trim();if(!text&&!allowEmpty){input.focus();return}if(window.PlovaneSecretBox?.takeFrom?.(input))return;
      if(run){problem.hidden=true;work(true);const long=setTimeout(()=>mayClose('Still working. You can close this; it carries on, and ⌘Z undoes it when it is done.'),LONG_WAIT);let why='';try{why=await run(text)}catch(error){why=error.message||'That did not work.'}clearTimeout(long);work(false);if(!box.open){if(why)toast(why,true);return}if(why){problem.textContent=why;problem.hidden=false;input.focus();return}}
      answer=text;box.close()};
    box.addEventListener('close',()=>{window.removeEventListener('keydown',guard,true);box.remove();again();done(answer);noteLayers()});document.body.append(box);box.showModal();input.focus();input.select();noteLayers()})}
  const LONG_WAIT=15000;
  let lastField=null;document.addEventListener('focusin',e=>{if(isEditing(e.target)&&!e.target.closest('dialog'))lastField=e.target});
  /**
   * Input: none
   * Output: function (call it when the dialog is off the page; void)
   * Processing: Remember the field being typed in under a dialog that is about to open; after a click on a button of the same sheet or editor (its Close), the field typed in just before. Closing the dialog with the mouse gives that field the focus back but leaves the page's selection in the dialog, so typing goes nowhere: it is left and entered again, with its caret where it was.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function holdField(){const now=document.activeElement,near=lastField?.closest('.studio-sheet,#code-editor,.code-panel'),at=isEditing(now)?now:near&&(now===document.body||near.contains(now)&&!now.matches(':focus-visible'))?lastField:null;if(!at)return ()=>{};const from=at.selectionStart,to=at.selectionEnd,back=at.selectionDirection;
    return ()=>{if(!at.isConnected||!at.getClientRects().length||$('dialog[open]'))return;at.blur();at.focus({preventScroll:true});if(from!=null)try{at.setSelectionRange(from,to,back)}catch(_){/* a kind of field with no caret to set */}}}
  /**
   * Input: title (string), message (string), options ({ok, cancel})
   * Output: Promise<boolean>
   * Processing: Ask a yes or no question in the page before something that loses work; false when cancelled or closed. A field under it can be typed in again at once.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function askConfirm(title,message,{ok='Continue',cancel='Cancel'}={}){return new Promise(done=>{const again=holdField(),box=document.createElement('dialog');let yes=false;box.className='modal ask-box';
    box.innerHTML=`<form><div class="modal-head"><h2>${esc(title)}</h2></div><div class="modal-body"><p>${esc(message)}</p><div class="modal-actions"><button type="button" class="secondary">${esc(cancel)}</button><button type="submit">${esc(ok)}</button></div></div></form>`;
    $('.secondary',box).onclick=()=>box.close();$('form',box).onsubmit=e=>{e.preventDefault();yes=true;box.close()};box.addEventListener('click',()=>{if(box.open&&!document.activeElement.closest('.ask-box button'))$('.secondary',box).focus()});  // a click beside its buttons leaves Enter to the safe answer
    box.addEventListener('close',()=>{box.remove();again();done(yes);noteLayers()});document.body.append(box);box.showModal();$('.secondary',box).focus();noteLayers()})}
  /**
   * Input: target (Element)
   * Output: boolean
   * Processing: Whether the person is in a field, so single-key shortcuts and board undo must stay out of the way.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function isEditing(target){return !!target?.closest?.('input,textarea,select,[contenteditable="true"]')}
  // What opens above the board, each with how to close it. The first list takes the keyboard while it is open. The second sits beside the board, which stays in use (⌘Z right after switching an overlay in its menu); true marks what only Back closes. Escape and Back both close the top one through closeTop, and nothing else listens for them, so one press never closes two.
  const POPUPS=[['.ov-pop',n=>n.remove()],['.menu-wrap.open',()=>closeMenus()],['.dc-menu',n=>{n.hidden=true}],['.connect-pick',n=>n.remove()],['.grant-pop',n=>n.remove()],['.sp-name',n=>tellEscape($('input',n))],['.lib-sheet',()=>window.PlovaneLibrary?.close()],['.studio-sheet',n=>{if(!tellEscape(n.contains(document.activeElement)?document.activeElement:n))window.PlovaneStudio?.close()}],['.quick-open',()=>window.PlovaneCodeView?.closeQuick()],['#mission-control',()=>closeMissionControl()],['#memory-board.shown',()=>window.PlovaneMemory?.back()]];
  const PANELS=[['.ex-menu',()=>window.PlovaneExplorer?.closeMenu?.()],['#autocomplete',()=>{$('#autocomplete').hidden=true}],['#toolbar-extra',()=>extraAction($('[data-action="toolbar-more"]'))],['#collab-panel',()=>window.PlovaneShare?.close?.()],['.secret-box',()=>window.PlovaneSecretBox?.close?.()],['.vs-ask:not(.vs-invite)',()=>window.PlovaneViewSetup?.close?.()],['.ov-structure',()=>closeDiagram()],['.op-panel.show',()=>window.PlovaneOpen?.close?.()],['.code-panel',()=>window.PlovaneCodeView?.close()],['#code-editor',()=>closeEditor()],['.workbench',()=>window.PlovaneWorkbench?.show(false),true],['.block-tray.open .tray-items',()=>$('#block-tray').classList.remove('open')],['#cli-panel.open',()=>menuClick('toggle-cli'),true]];
  const isShown=n=>!n.hidden&&n.getClientRects().length>0;
  /**
   * Input: none
   * Output: boolean
   * Processing: Whether a dialog, sheet, menu or popover is open above the board, or something covers all of it.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function layerOpen(){return $$(['dialog[open]',...POPUPS.map(p=>p[0])].join()).some(isShown)}
  let layerOrder=[];
  /**
   * Input: none
   * Output: object[] ({node, close, backOnly, above})
   * Processing: What is open above and beside the board now, the one on top last: in the order they were opened, those that take the keyboard (above) over the panels.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function openLayers(){const now=[...PANELS,...POPUPS].map(([sel,close,backOnly],n)=>({node:$$(sel).find(isShown),close,backOnly,above:n>=PANELS.length})).filter(l=>l.node);
    layerOrder=[...layerOrder.map(l=>now.find(m=>m.node===l.node)).filter(Boolean),...now.filter(m=>!layerOrder.some(l=>l.node===m.node))];return [...layerOrder.filter(l=>!l.above),...layerOrder.filter(l=>l.above)]}
  let telling=false;
  /**
   * Input: node (Element)
   * Output: boolean
   * Processing: Press Escape inside a sheet or box that uses it for something of its own first (a list open in it); whether it did.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function tellEscape(node){telling=true;try{return !node.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))}finally{telling=false}}
  /**
   * Input: back (boolean: Back was pressed, not Escape)
   * Output: boolean
   * Processing: Close the one thing on top: full screen first, since it hides everything but dialogs, then the last layer opened. A layer that is busy, or asks about unsaved edits, may stay. Whether there was one.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function closeTop(back=false){if(document.body.classList.contains('relax')){relax(false);return true}
    const top=openLayers().filter(l=>back||!l.backOnly).pop();if(!top)return false;top.close(top.node);noteLayers();return true}
  /**
   * Input: none
   * Output: void
   * Processing: Take note of what opened or closed since last time: the order panels opened in, and, on a page with nothing to go back to, a history entry so that Back closes a dialog or panel instead of leaving the page with what was typed in it. The entry goes when nothing is open.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function noteLayers(){const open=openLayers().length>0||layerOpen()||document.body.classList.contains('relax');if(typeof nav==='undefined'||!nav.last||nav.ours||nav.applying)return;
    if(open&&nav.at===0&&!nav.guard){nav.guard=true;nav.at=1;window.history.pushState({plovane:{...nav.last,up:nav.up,at:1,guard:true}},'')}
    else if(!open&&nav.guard){nav.guard=false;if(window.history.state?.plovane?.guard){ourStep();window.history.back()}}}
  /**
   * Input: none
   * Output: void
   * Processing: The page is about to step through its history itself, so the next popstate is not the person's Back. If none comes within a second, that is over; a step just before must not end it sooner.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function ourStep(){nav.ours=Date.now();clearTimeout(nav.timer);nav.timer=setTimeout(()=>{nav.ours=0},1000)}
  // What is open is looked at before a press does anything too, so of two things opened in a row the later one is on top.
  for(const kind of ['pointerdown','click','keydown','keyup'])document.addEventListener(kind,()=>{openLayers();setTimeout(noteLayers,0);clearTimeout(noteLayers.later);noteLayers.later=setTimeout(noteLayers,500)},true);
  function esc(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
  function styleFor(b){return state.data?.block_styles?.[b.id]||{}}
  function savePreferences(){localStorage.setItem('plovane-whiteboard-preferences',JSON.stringify(preferences))}
  function applyCodePreferences(){document.documentElement.style.setProperty('--code-font-size',`${preferences.codeFontSize}px`);document.body.dataset.codeTheme=preferences.codeTheme}
  const gridPaint={anchor:0,period:0,key:''};
  /**
   * Input: none
   * Output: void
   * Processing: Draw the dot grid on its own layer. The pattern is painted once per zoom range and then only
   *   moved and scaled with a GPU transform, so zooming and panning never repaint the whole canvas.
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  function updateGrid(){const v=$('#canvas-viewport');$('#zoom-label').textContent=`${Math.round(state.scale*100)}%`;let layer=$('#grid-layer');if(!layer){layer=document.createElement('div');layer.id='grid-layer';layer.setAttribute('aria-hidden','true');v.prepend(layer)}v.style.backgroundImage='none';
    if(!preferences.gridVisible){layer.hidden=true;return}layer.hidden=false;const dark=document.body.dataset.theme==='dark',key=`${document.body.dataset.theme}|${preferences.gridSpacing}|${preferences.gridContrast}`;let k=state.scale/(gridPaint.anchor||state.scale);
    if(!gridPaint.anchor||k<.85||k>1.25||gridPaint.key!==key){const z=state.scale,base=Math.max(8,Math.min(48,preferences.gridSpacing*z)),major=base*5,fade=Math.max(.25,Math.min(1,preferences.gridContrast)),warm=document.body.dataset.theme==='plovane',minorColor=dark?`rgba(120,128,145,${.34*fade})`:warm?`rgba(176,146,98,${.32*fade})`:`rgba(140,148,162,${.28*fade})`,majorColor=dark?`rgba(95,103,120,${.34*fade})`:warm?`rgba(196,170,126,${.30*fade})`:`rgba(160,168,182,${.28*fade})`;
      layer.style.backgroundImage=`radial-gradient(circle, ${minorColor} ${Math.max(.55,z*.8)}px, transparent ${Math.max(.8,z*.95)}px),linear-gradient(to right, transparent ${major-1}px,${majorColor} ${major-1}px,${majorColor} ${major}px,transparent ${major}px),linear-gradient(to bottom, transparent ${major-1}px,${majorColor} ${major-1}px,${majorColor} ${major}px,transparent ${major}px)`;layer.style.backgroundSize=`${base}px ${base}px,${major}px ${major}px,${major}px ${major}px`;
      Object.assign(gridPaint,{anchor:z,period:major,key});k=1}
    const P=gridPaint.period*k,tx=((state.x%P)+P)%P-P,ty=((state.y%P)+P)%P-P;layer.style.transform=`translate(${tx}px,${ty}px) scale(${k})`}
  /* ---- Nested zoom: the project as boxes inside boxes ----
   * The canvas always looks at one block (the focus, or the whole project).
   * Its children are cards; each card already shows its own children as
   * small tiles, laid out with the same proportions they get once you are
   * inside it. Zooming into a card until it fills the screen makes it the
   * focus and remaps the camera, so the tiles simply become cards. A block
   * with no children shows its code. Zooming out past the frame goes up. */
  const FRAME_W=1600,ENTER_AT=.6,LEAVE_AT=.42,HIDDEN=new Set(['agent','scan']);
  // Input: b (object)  Output: boolean  Processing: Whether a block is left off the drawing: an agent or scan, or a file or
  //   folder no longer on disk (the project sync marks it status "missing"; a board file committed with a folder the
  //   checkout lacks drew it as if it were there).
  const unseen=b=>HIDDEN.has(b.kind)||(b.status==='missing'&&(b.kind==='file'||b.kind==='folder'));
  const chainCache={src:null,out:null,absorbed:new Map()};  // rawBlocks: the board's blocks with runs of one-folder folders folded
  const groupsCache={src:null,merged:null,kids:new Map(),parentOf:new Map()};const fitAsks=new Map();  // levelId|max -> the card ids last fitted there (ensureGroups)  // see ensureGroups
  const CODE_PX=14.5;  // the most a file's own code level is drawn on screen when fitted (codeHTML)
  const KIND_ORDER={service:0,server:0,endpoint:1,database:1,queue:1,external:1,folder:2,group:2,slot:2,file:3,class:4,function:4,step:4,code:5,note:6};
  const nest={stack:[],items:new Map(),code:{},target:null,anim:0,anchor:null,hold:false,wheelAt:0,blend:null,blendSync:null};
  // Multi-whiteboard: the main board plus sub-whiteboards promoted from folders. Each remembers its
  // own zoom path and camera. Switching boards saves the current one's view and restores the next.
  const boards={list:[{id:'main',name:'Whiteboard',root:null,parent:null,at:Date.now()}],active:'main',views:{}};let boardsKey='';
  const unsavedBoards=[];  // additions and removals this browser could not store yet
  /**
   * Input: saved (object | null)
   * Output: object[] | null
   * Processing: The whiteboards of a saved list, or null when there is none that can be used.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function savedList(saved){const list=Array.isArray(saved?.list)?saved.list.filter(b=>b&&b.id):[];return list.some(b=>b.id==='main')?list:null}
  /**
   * Input: none
   * Output: void
   * Processing: Take over the saved list of sub-whiteboards, which another window of this project may have changed, with the zoom of those that are new here. This window's own zooms and open sub-whiteboard stay.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function readBoards(){const saved=boardsKey?store(boardsKey,null):null,list=savedList(saved);if(!list)return;for(const b of list)if(saved.views?.[b.id]&&!boards.list.some(x=>x.id===b.id))boards.views[b.id]=saved.views[b.id];boards.list=list}
  /**
   * Input: change ((list: object[]) => object[], optional: this window's own addition or removal; doing it twice must be the same as once)
   * Output: void
   * Processing: Remember the folder sub-whiteboards of the open project in this browser. The list is read again first and only the change is made to it, so two windows never undo each other's.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function saveBoards(change){if(change)unsavedBoards.push(change);readBoards();for(const make of unsavedBoards)boards.list=make(boards.list);if(!boardsKey){unsavedBoards.length=0;return}
    const views=Object.fromEntries(Object.entries(boards.views).filter(([id])=>boards.list.some(b=>b.id===id)));try{localStorage.setItem(boardsKey,JSON.stringify({...boards,views}));unsavedBoards.length=0}catch(_){/* no room or no storage: the change is made again with the next save */}}
  /**
   * Input: e (StorageEvent: another window of this browser saved something)
   * Output: void
   * Processing: Show the sub-whiteboards another window made or deleted. When the one open here was deleted there, go to the whiteboard around it and say so.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function followBoards(e){if(!boardsKey||e.key!==boardsKey)return;const was=currentBoard(),names=()=>JSON.stringify(boards.list.map(b=>[b.id,b.name])),before=names();readBoards();const gone=!boards.list.some(b=>b.id===boards.active);if(!gone&&names()===before)return;
    if(gone){const to=liveBoard(was.parent);switchBoard(to.id,{animate:false});if(was.root)toast(`“${was.name}” was deleted in another window. Back to ${boardName(to)}.`)}else render();
    if(!$('#mission-control').hidden)renderMissionControl()}
  window.addEventListener('storage',followBoards);
  /**
   * Input: project (string)
   * Output: void
   * Processing: Load the project's own sub-whiteboards, once; a list saved before they were kept per project moves to the first project opened.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function useProject(project){const key=`plovane-boards:${project||''}`;if(!project||key===boardsKey)return;boardsKey=key;unsavedBoards.length=0;let saved=store(key,null);if(!saved){saved=store('plovane-boards',null);try{localStorage.removeItem('plovane-boards')}catch(_){}}
    const list=savedList(saved);if(list)boards.list=list;boards.views=saved?.views||{};const open=boards.list.find(b=>b.id===saved?.active);boards.active=open&&(!open.root||rootOf(open))?open.id:'main';saveBoards()}
  function currentBoard(){return boards.list.find(b=>b.id===boards.active)||boards.list[0]}
  /**
   * Input: b (object: a whiteboard of boards.list)
   * Output: string | null
   * Processing: The block at the top of a sub-whiteboard: its folder, or the folder standing for it in a folded run of folders; null for a whole whiteboard, and when the folder is gone.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function rootOf(b){const all=boardBlocks(),id=b?.root;return id?(all[id]?id:all[chainCache.absorbed.get(id)]?chainCache.absorbed.get(id):null):null}
  /**
   * Input: id (string: a whiteboard of boards.list)
   * Output: object
   * Processing: That whiteboard, or the nearest one around it whose folder still exists.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function liveBoard(id){let b=boards.list.find(x=>x.id===id);for(let n=0;b?.root&&!rootOf(b)&&n<20;n++)b=boards.list.find(x=>x.id===b.parent);return !b||b.root&&!rootOf(b)?boards.list[0]:b}
  /**
   * Input: b (object: a whiteboard of boards.list)
   * Output: string
   * Processing: What a whiteboard is called: the first one is the open tab's own board, whichever tab that is, with the tab's name.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function boardName(b){return b.id==='main'?boardLabel(tabs.active).replace(/^▤ /,''):b.name}
  // The top of the open whiteboard tab: its folder sub-board's name on the main whiteboard, else the tab's own name.
  function rootTitle(){const b=currentBoard();return tabs.active===MAIN_BOARD?(b.parent?b.name:'Whiteboard'):boardLabel(tabs.active).replace(/^▤ /,'')}
  function subboardFor(folderId){return boards.list.find(b=>b.root===folderId)}
  function captureView(){return {stack:nest.stack.map(e=>({...e})),scale:state.scale,x:state.x,y:state.y}}
  /**
   * Input: id (string), animate (boolean), back (boolean: going up out of the sub-whiteboard, from where the zoom went in)
   * Output: void
   * Processing: Open the main board or a sub-whiteboard as it was left: its zoom path and camera. A view saved with another top than the sub-whiteboard's folder is not used. A whiteboard left by zooming into a sub-whiteboard was left zoomed far in: it is fitted, unless the zoom goes on out of it (back). One whose folder is gone is not opened.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function switchBoard(id,{animate=true,back=false}={}){const target=boards.list.find(b=>b.id===id);if(!target)return;if(target.root&&!rootOf(target)){toast(`The folder of “${target.name}” is not on this whiteboard any more.`,true);return}if(id!==boards.active)forgetGroups();boards.views[boards.active]=captureView();boards.active=id;const saved=boards.views[id];state.selected=null;hidePopup();
    if(saved&&saved.stack&&saved.stack.length&&saved.stack[0].id===rootOf(target)){nest.stack=saved.stack.map(e=>({...e}));if(saved.zoomedIn&&!back){render();fit(animate)}else{state.scale=saved.scale;state.x=saved.x;state.y=saved.y;render()}}
    else{nest.stack=[];render();fit(animate)}
    saveBoards();fadeIn()}
  /**
   * Input: folderBlock (object)
   * Output: object | null
   * Processing: Make a folder a sub-whiteboard, or give the one it already has, also when another window made it.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function createSubBoard(folderBlock){if(!folderBlock)return null;readBoards();const found=subboardFor(folderBlock.id);if(found)return found;const id='wb-'+Math.random().toString(36).slice(2,8);const board={id,name:folderBlock.name||folderBlock.id,root:folderBlock.id,plo:tabs.active,parent:boards.active,at:Date.now()};saveBoards(list=>list.some(b=>b.id===id)?list:[...list,board]);return board}
  /**
   * Input: id (string)
   * Output: void
   * Processing: Delete a sub-whiteboard, never the main one; when it is open, go to the whiteboard around it first.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function deleteSubBoard(id){const board=boards.list.find(b=>b.id===id);if(!board?.root)return;if(boards.active===id)switchBoard(liveBoard(board.parent).id,{animate:false});delete boards.views[id];saveBoards(list=>list.filter(b=>b.id!==id))}
  /**
   * Input: none
   * Output: void
   * Processing: When the folder of the open sub-whiteboard is gone from the board, go to the whiteboard around it and say so. The sub-whiteboard is kept (but not offered), so undoing the deletion brings it back.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function leaveGoneBoard(){const b=currentBoard();if(!b.root||rootOf(b))return;const to=liveBoard(b.parent);switchBoard(to.id,{animate:false});toast(`The folder of “${b.name}” is gone. Back to ${boardName(to)}.`)}
  function boardChain(id){const chain=[];let cur=boards.list.find(b=>b.id===id),g=0;while(cur&&g++<20){chain.unshift(cur);cur=cur.parent?boards.list.find(b=>b.id===cur.parent):null}return chain}
  /**
   * Input: b (object)
   * Output: object
   * Processing: A block's stored position (kept for the details dialog).
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function position(b){const a=state.data?.absolute?.[b.id];if(Array.isArray(a))return {x:a[0],y:a[1],w:b.w,h:b.h};return a||b}
  /**
   * Input: none
   * Output: object
   * Processing: The board's blocks by id.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function boardBlocks(){const raw=rawBlocks(),all=ensureGroups(raw).merged||raw;return window.PlovaneFunctions?.mergeInto?.(all)||all}
  /**
   * Input: none
   * Output: object
   * Processing: The board's own blocks by id, without the groups drawn for crowded levels; a run of folders that each
   *   hold only the next one is folded into one ("src/main/java/expo › notifications", sections.js collapseChains), so no
   *   click shows a level of one folder. Cached per board version.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  /**
   * Input: none
   * Output: void
   * Processing: Drop every remembered grouping (grouping.js keeps each level's groups so adding a card moves little);
   *   called when another whiteboard, project or sub-board opens, so a near copy of the last board groups afresh.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function forgetGroups(){window.PlovaneGrouping?.forget?.();groupsCache.src=null;fitAsks.clear()}
  function rawBlocks(){const src=(state.data?.board||state.data||{}).blocks||{};const C=window.PlovaneSections?.collapseChains;if(!C)return src;if(chainCache.src!==src){const r=C(src,unseen);chainCache.src=src;chainCache.out=r.blocks;chainCache.absorbed=r.absorbed}return chainCache.out}
  /* ---- Groups for crowded levels (grouping.js) ----
   * A level with more than PlovaneGrouping.MAX_CARDS blocks shows them gathered into named groups (tests, settings,
   * files that share a name or import each other, ...), nested where needed. Groups are drawn only: they are
   * never sent to the server, so commands, files and undo see the real blocks. Recomputed when the board changes. */
  /**
   * Input: raw (object)
   * Output: object
   * Processing: The groups for every crowded level of the board (cached per board version): merged (real and group
   *   blocks by id), kids (level id or '' for the top -> the ids it shows) and parentOf (block id -> its group).
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function ensureGroups(raw){if(groupsCache.src===raw)return groupsCache;groupsCache.src=raw;groupsCache.merged=null;groupsCache.kids=new Map();groupsCache.parentOf=new Map();
    const G=window.PlovaneGrouping;if(!G)return groupsCache;const virtual={},byParent=new Map();
    Object.values(raw).forEach(b=>{if(unseen(b))return;const key=b.parent&&raw[b.parent]?b.parent:'';if(!byParent.has(key))byParent.set(key,[]);byParent.get(key).push(b)});
    const arrows=state.data?.arrows?.length?state.data.arrows:Object.values((state.data?.board||state.data||{}).arrows||{});
    // Input: list (object[])  Output: [string,string][]  Processing: The arrows between these blocks, counting arrows to anything inside them.
    const edgesAmong=list=>{const inList=new Map(list.map(b=>[b.id,b]));const holder=id=>{let cur=raw[id],guard=0;while(cur&&guard++<40){if(inList.has(cur.id))return cur.id;cur=raw[cur.parent]}return null};
      const out=[];arrows.forEach(a=>{const s=holder(a.source||a.from),t=holder(a.target||a.to);if(s&&t&&s!==t)out.push([s,t])});return out};
    // Input: levelId (string), list (object[]), edges (array), depth (number)  Output: void  Processing: Group one level and, inside each big group, its members.
    const place=(levelId,list,edges,depth)=>{const units=depth>3?null:G.group(sortLevel(list),edges);if(!units)return;
      groupsCache.kids.set(levelId,units.map(u=>u.isGroup?register(u,levelId,edges,depth):u.id))};
    const register=(g,parentId,edges,depth,tag='')=>{const id=`group:${parentId||'top'}:${tag}${g.key}`;virtual[id]={id,kind:'group',name:g.name,parent:parentId||null,meta:{summary:g.summary,virtual:true,count:g.members.length}};
      const members=g.members.map(m=>m.isGroup?register(m,id,edges,depth+1,tag):m.id);groupsCache.kids.set(id,members);if(!tag)members.forEach(m=>groupsCache.parentOf.set(m,id));
      const real=g.members.filter(m=>!m.isGroup);if(real.length===g.members.length&&real.length>G.MAX_CARDS)place(id,real,edges,depth+1);return id};
    for(const [key,list] of byParent){const shown=outlineFilter(list);if(shown.length>G.MAX_CARDS)place(key,shown,edgesAmong(shown),0)}
    // fit(levelId, cards, max): the cards gathered into at most max groups, for a view that shows several levels at
    // once (sections.js puts each top folder's cards side by side). Its groups are extra: zooming in still shows the level.
    const fitMemo=new Map();groupsCache.fit=(levelId,list,max)=>{const key=`${levelId}|${max}|${list.map(b=>b.id).join(',')}`;if(fitMemo.has(key))return fitMemo.get(key);fitAsks.set(`${levelId}|${max}`,list.map(b=>b.id));
      const units=list.length>max?G.group(list,edgesAmong(list.filter(b=>raw[b.id])),max):null,tag=`fit${max}-`;
      const out=units?units.map(u=>u.isGroup?virtual[register(u,levelId||'',[],0,tag)]:u):list;if(units)groupsCache.merged=Object.assign(groupsCache.merged||{},raw,virtual);fitMemo.set(key,out);return out};
    groupsCache.merged=Object.keys(virtual).length?Object.assign({},raw,virtual):null;
    // A board refresh rebuilds the groups, but the overview's fitted groups are only made while the overview draws: make
    // the ones asked for before again, so a view zoomed into one (a click that refreshes the board) stays where it is.
    for(const [k,ids] of fitAsks){const at=k.lastIndexOf('|'),list=ids.map(id=>raw[id]||virtual[id]).filter(Boolean);if(list.length===ids.length)groupsCache.fit(k.slice(0,at),list,Number(k.slice(at+1)))}
    return groupsCache}
  /**
   * Input: id (string | null)
   * Output: string | null
   * Processing: The block on the board that a card stands for: the block itself, or, for a group (only a way to draw a crowded folder; the server does not know it), the folder it is in; null at the top of the project.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function realBlock(id){const all=boardBlocks();let b=all[id];for(let guard=0;b?.meta?.virtual&&guard<20;guard++)b=all[b.parent];return b?.id||null}
  /**
   * Input: b (object)
   * Output: string | null
   * Processing: The block a block is drawn inside: its group on a crowded level, else its parent.
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function drawnParent(b){if(!b)return null;ensureGroups(rawBlocks());return groupsCache.parentOf.get(b.id)||b.parent||null}
  /**
   * Input: b (object)
   * Output: number
   * Processing: The first line a block covers, for ordering.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function lineOf(b){return Number(b.meta?.lines?.[0]??0)}
  /**
   * Input: id (string | null)
   * Output: object[]
   * Processing: The blocks drawn inside a block (or at the top of the project), AI outline first; a file with no
   *   blocks inside shows its functions and classes once functions-view.js has them.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function childrenOf(id){const raw=rawBlocks(),cache=ensureGroups(raw),all=boardBlocks(),grouped=cache.kids.get(id==null?'':id),FN=window.PlovaneFunctions;
    if(grouped)return grouped.map(k=>all[k]).filter(Boolean);
    if(all[id]?.meta?.virtual)return FN?.childrenOf?.(all[id])||[];
    const own=sortLevel(outlineFilter(Object.values(raw).filter(b=>!unseen(b)&&(id==null?(!b.parent||!raw[b.parent]):b.parent===id))));
    return own.length||all[id]?.kind!=='file'?own:FN?.childrenOf?.(all[id])||own}
  /**
   * Input: list (object[])
   * Output: object[]
   * Processing: A level's blocks without the parser's function blocks once the AI has outlined that code.
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function outlineFilter(list){return list.some(b=>b.meta?.source==='ai')?list.filter(b=>b.meta?.source==='ai'||!['function','class','step'].includes(b.kind)):list}
  /**
   * Input: list (object[])
   * Output: object[]
   * Processing: A level's blocks in reading order: services, then folders, then files, then code; by line; by name.
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function sortLevel(list){return list.slice().sort((a,b)=>(KIND_ORDER[a.kind]??7)-(KIND_ORDER[b.kind]??7)||lineOf(a)-lineOf(b)||String(a.name).localeCompare(String(b.name)))}
  /**
   * Input: b (object)
   * Output: object | null
   * Processing: Where a block's code is: file path and line range, or inline demo code.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function codeSource(b){if(!b)return null;if(b.meta?.code)return {inline:b.meta.code,from:1,to:Infinity};const path=b.meta?.file||(['file','code'].includes(b.kind)?b.path:null);if(!path)return null;const l=b.meta?.lines;return {path,from:l?Number(l[0]):1,to:l?Number(l[1]):Infinity}}
  /**
   * Input: id (string)
   * Output: boolean
   * Processing: Whether zooming into a block shows anything (blocks or code).
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function enterable(id){return childrenOf(id).length>0||!!codeSource(boardBlocks()[id])}
  /**
   * Input: r (object)
   * Output: object
   * Processing: The part of a box below its title, where its children or code go.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function innerOf(r){const head=Math.min(r.w*.12,r.h*.3);return {x:r.x,y:r.y+head,w:r.w,h:r.h-head,head}}
  /**
   * Input: n (number), r (object)
   * Output: object[]
   * Processing: n cells filling a box, in the column count that keeps them closest to 16:10.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function grid(n,r){if(!n)return [];const m=Math.min(r.w,r.h),pad=m*.05,gap=m*.035,W=r.w-2*pad,H=r.h-2*pad;let best=null;
    for(let cols=1;cols<=n;cols++){const rows=Math.ceil(n/cols),cw=(W-gap*(cols-1))/cols,ch=(H-gap*(rows-1))/rows;if(cw<=0||ch<=0)continue;const score=Math.abs(Math.log(cw/ch/1.6));if(!best||score<best.score)best={cols,cw,ch,score}}
    if(!best)return [];return Array.from({length:n},(_,i)=>({x:r.x+pad+(i%best.cols)*(best.cw+gap),y:r.y+pad+Math.floor(i/best.cols)*(best.ch+gap),w:best.cw,h:best.ch}))}
  /**
   * Input: kids (object[]), r (object)
   * Output: object[]
   * Processing: Where a level's cards go: layered by their arrows (layout.js: importers above what they import, ordered to
   *   cut crossings; function calls count too), else the plain grid; remembered per level, box size and arrow set
   *   (and how many function calls are known), so redraws and zooms cost nothing.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  /**
   * Input: ids (string[]: the cards drawn together)
   * Output: Array<[string, string, number]> (source, target, how many arrows)
   * Processing: The project's arrows and the calls between functions (levelArrows) lifted to these cards (an end climbs
   *   its drawn parents, arrows.js merge), same-pair arrows counted.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function levelEdges(ids){const A=window.PlovaneArrows;if(!A||!state.data)return [];const all=boardBlocks(),set=new Set(ids);
    return A.merge(levelArrows(),id=>all[id]?drawnParent(all[id]):null,id=>set.has(id)).map(g=>[g.s,g.t,g.count])}
  /**
   * Input: none
   * Output: object[] (arrows)
   * Processing: Every arrow a level is laid out by and drawn with: the project's, plus the calls between functions
   *   inside files (functions-view.js), so a function level is ordered by its calls as its arrows are drawn.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function levelArrows(){const board=state.data?.board||state.data||{},arrows=state.data?.arrows?.length?state.data.arrows:Object.values(board.arrows||{}),fn=window.PlovaneFunctions?.arrows?.()||[];return fn.length?arrows.concat(fn):arrows}
  const cellsCache=new Map();
  function cellsOf(kids,r){const L=window.PlovaneLayout;if(!L||!window.PlovaneArrows||kids.length<2)return grid(kids.length,r);
    const board=state.data?.board||state.data||{},arrows=state.data?.arrows?.length?state.data.arrows:Object.values(board.arrows||{}),fns=window.PlovaneFunctions?.arrows?.().length||0,ids=kids.map(k=>k.id),key=ids.join('\u0001')+`|${r.x},${r.y},${r.w},${r.h}`;
    const hit=cellsCache.get(key);if(hit&&hit.arrows===arrows&&hit.fns===fns&&hit.raw===rawBlocks())return hit.cells;
    const edges=levelEdges(ids),cells=edges.length?L.place(ids,edges,r):grid(kids.length,r);if(cellsCache.size>200)cellsCache.clear();cellsCache.set(key,{arrows,fns,raw:rawBlocks(),cells});return cells}
  /**
   * Input: b (object)
   * Output: boolean
   * Processing: A function or method card from functions-view.js with nothing inside it (shown as a short card).
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function fnLeaf(b){return !!b?.meta?.fnview&&b.kind==='function'&&!childrenOf(b.id).length}
  /**
   * Input: kids (object[]: function cards), w (number: frame width)
   * Output: {cells: object[], h: number (the frame's height)}
   * Processing: Short cards sized to a title and two summary lines, at most 4 a row in balanced rows (5 cards: 3+2),
   *   with wide gaps so call arrows run between cards (more a row and tighter gaps when that would not fit a short wide
   *   window at 70%: layout.js compactGrid); layout.js orders them by their calls. The frame is as tall as
   *   its title band plus the rows.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function compactCells(kids,w){const n=kids.length,G=window.PlovaneLayout?.compactGrid?window.PlovaneLayout.compactGrid(n,w,roomOf()):null,rows=G?G.rows:Math.ceil(n/4),cols=G?G.cols:Math.ceil(n/rows),gap=G?G.gap:w*.06,rowGap=G?G.rowGap:w*.07,pad=G?G.pad:w*.035,ch=G?G.ch:w*.08,cw=G?G.cw:Math.min(w*.3,(w-2*pad-gap*(cols-1))/cols);
    const H=2*pad+rows*ch+(rows-1)*rowGap,head=Math.min(w*.12,H*3/7),bw=cols*cw+(cols-1)*gap+2*pad,box={x:(w-bw)/2,y:head,w:bw,h:H},L=window.PlovaneLayout,ids=kids.map(k=>k.id),edges=L&&window.PlovaneArrows&&n>1?levelEdges(ids):[];
    let cells=null;if(edges.length){try{cells=L.place(ids,edges,box,{ratio:cw/ch,pad,gap})}catch(_){cells=null}}
    if(!cells||cells.some(c=>!(c.w>0)))cells=ids.map((_,i)=>{const r=Math.floor(i/cols),inRow=r<rows-1?cols:n-r*cols,x0=box.x+pad+(cols-inRow)*(cw+gap)/2;return {x:x0+(i%cols)*(cw+gap),y:head+pad+r*(ch+rowGap),w:cw,h:ch}});
    else cells=cells.map(c=>{const h=Math.min(c.h,ch),cw2=Math.min(c.w,cw);return {x:c.x+(c.w-cw2)/2,y:c.y+(c.h-h)/2,w:cw2,h}});
    return {cells,h:head+H}}
  /**
   * Input: inner (object)
   * Output: object
   * Processing: Font, line height and padding for code shown in a box, proportional to its width; a few lines grow to
   *   fill the box, but never past most (board units) when given: a file's own code level passes about 14.5px on screen at
   *   the zoom it is fitted at, so a short file is not drawn at 30px.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function codeMetrics(inner,n=0,most=Infinity){const pad=inner.w*.03,fill=n?(inner.h-2*pad)/(n*1.55):0,font=Math.max(inner.w/95,Math.min(inner.w/42,most,fill||inner.w/95)),line=font*1.55;return {font,line,pad}}
  /**
   * Input: source (object)
   * Output: string[] | null
   * Processing: The lines a block covers, once its file has been fetched (fetching it the first time, as background work: the card says "Loading code…").
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function codeLines(source){if(!source)return null;if(source.inline!=null)return String(source.inline).split('\n');const entry=nest.code[source.path];
    if(!entry){nest.code[source.path]={loading:true};request('command',{method:'POST',quiet:true,body:JSON.stringify({command:`/open ${quoteArg(source.path)}`})}).then(d=>{nest.code[source.path]={text:d.result?.content??''};render()}).catch(e=>{nest.code[source.path]={error:e.message};render()});return null}
    if(entry.error)return ['// '+entry.error];if(entry.text==null)return null;const all=entry.text.split('\n');return all.slice(source.from-1,Math.min(all.length,source.to))}
  const KW=new Set('def class return if elif else for while try except finally with as import from raise yield lambda pass break continue and or not in is None True False async await function const let var new this export default switch case throw catch typeof interface type extends implements public private static void null undefined true false self package fun val override final abstract protected internal companion func guard nil struct enum protocol extension super'.split(' '));
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Look again at the files whose code is drawn on the board (another program may have saved them; that alone sends no event) and draw again when one differs. At most 12 at a time, the ones not looked at for longest first.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function lookAgainAtCode(){if(lookAgainAtCode.busy||document.hidden||!state.online||!$('#blocks .nest-code'))return;lookAgainAtCode.busy=true;
    try{const drawn=new Set([focusEntry().id,...nest.items.keys()].map(id=>{const b=boardBlocks()[id];return b?.path||b?.meta?.file}).filter(p=>nest.code[p]?.text!=null)),paths=[...drawn].sort((a,b)=>(nest.code[a].at||0)-(nest.code[b].at||0)).slice(0,12);let changed=false;
      await Promise.all(paths.map(async path=>{const was=nest.code[path];was.at=performance.now();try{const text=(await request('command',{method:'POST',quiet:true,body:JSON.stringify({command:`/open ${quoteArg(path)}`})})).result?.content;if(text!=null&&nest.code[path]===was&&text!==was.text){nest.code[path]={text,at:was.at};changed=true}}catch(_){/* gone or offline: the next change event or the banner says so */}}));
      if(changed)render()}finally{lookAgainAtCode.busy=false}}
  setInterval(lookAgainAtCode,4000);window.addEventListener('focus',()=>lookAgainAtCode());
  /**
   * Input: line (string), state ({language, block, triple}, changed as lines are read)
   * Output: string
   * Processing: One line of code as escaped HTML with keywords, strings, numbers and comments coloured, read by the code reader's own scanner (code-blocks.js scanLine), so every view agrees on what is a comment in each language.
   *   The state carries an open docstring or comment from one line to the next.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function highlight(line,state={language:'python'}){const scan=window.PlovaneCodeBlocks?.scanLine;if(!scan)return esc(line);let out='';
    scan(line,state.language,state,(cls,text)=>{const ink={cm:'c',str:'s',num:'n',kw:'k'}[cls]||(cls&&state.language!=='text'&&KW.has(text)?'k':''),t=esc(text);out+=ink?`<span class="${ink}">${t}</span>`:t});return out}
  /**
   * Input: source (object)
   * Output: object
   * Processing: The colouring state at a box's first line: its language, and whether a docstring or comment opened above it is still open.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function codeState(source){const CB=window.PlovaneCodeBlocks,language=source.path&&CB?CB.colourOf(source.path):'python',entry=CB&&source.path&&source.from>1?nest.code[source.path]:null;if(!entry?.text)return {language,block:false,triple:null};
    const at=entry.colours||={lines:entry.text.split('\n')};at.cache||=CB.lineStates.create(at.lines.length);return {language,...CB.lineStates(at.cache,at.lines,language,source.from-1)}}
  /**
   * Input: source (object), inner (object), all (boolean)
   * Output: object
   * Processing: The code panel for a box (every line, or only the ones that fit), the height it needs and its font size; every line
   *   (a file's own code level, fitted to the window's width) is drawn at most CODE_PX on screen at that fit.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function codeHTML(source,inner,all,sizing=inner){const lines=codeLines(source),{font,line,pad}=codeMetrics(sizing,lines?lines.length:0,all?CODE_PX*sizing.w/roomOf().w:Infinity);
    if(!lines)return {html:`<div class="nest-code loading" style="left:${inner.x+pad}px;top:${inner.y+pad}px;width:${inner.w-2*pad}px;font-size:${font}px">Loading code…</div>`,height:0};
    const fit=all?Math.min(lines.length,4000):Math.max(1,Math.floor((inner.h-2*pad)/line)),shown=lines.slice(0,fit),first=source.from||1;
    const colour=codeState(source),rows=shown.map((l,i)=>`<div><i>${first+i}</i>${highlight(l,colour)||' '}</div>`).join('');
    const more=all&&lines.length>fit?`<div class="more">… ${lines.length-fit} more lines; use Edit code to see them all</div>`:'';
    return {html:`<div class="nest-code" style="--w:${inner.w};left:${inner.x+pad}px;top:${inner.y+pad}px;width:${inner.w-2*pad}px;${all?'':`height:${inner.h-2*pad}px;`}font-size:${font}px;line-height:${line}px">${rows}${more}</div>`,height:2*pad+(shown.length+(more?1:0))*line,font}}
  /**
   * Input: b (object)
   * Output: string
   * Processing: The one-line description shown under a block's name (a raw "Input: … Output: …" comment header
   *   from an older board reads as its Output part; never the Input/Output labels). A nested AI group with no
   *   summary shows its file count, so its card is not drawn empty.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function summaryOf(b){return plainSummary(rawSummaryOf(b))}
  /**
   * Input: b (object)
   * Output: string
   * Processing: The summary line on a card: summaryOf, except that a bare path (no summary known) shows only its last
   *   two parts (naming.js pathTail), so a deep folder's path is not cut at the card's edge; a folded run of folders
   *   with no summary says where it is ("in src/main/java/expo"), its title being only its last folder.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function cardSum(b){const c=b.meta?.chain;if(c&&!b.meta.summary&&!b.meta.description)return `in ${window.PlovaneSections.slashBreaks(c.prefix)}`;const s=summaryOf(b),t=window.PlovaneNaming?.pathTail?window.PlovaneNaming.pathTail(s,b.path):s;return window.PlovaneSections?.wordBreaks?window.PlovaneSections.wordBreaks(t):t}
  /**
   * Input: text (string)
   * Output: string
   * Processing: A file's five-line comment header ("Input: … Output: … Processing: …") as readable text: its Output
   *   part, else its Processing part, else what it takes in (the first of three words or more), else nothing; any
   *   other text as it is.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function pinMark(b){const held=b?.meta?.pinned||[];return held.length?`<span class="nest-pin" title="You arranged this (${esc(held.join(', '))}), so the whiteboard AI leaves it alone. Click the block to unpin it.">📌</span>`:''}
  function plainSummary(text){const t=String(text||'');if(!/^\s*(Input|Output|Processing)\s*:/i.test(t))return t;
    const part=k=>{const m=new RegExp(`\\b${k}\\s*:\\s*([\\s\\S]*?)(?=\\b(?:Input|Output|Processing|Changed by|Date|Run)\\s*:|$)`,'i').exec(t);return m?m[1].replace(/[\s…]+$/,'').trim():''};
    const enough=x=>x.split(/\s+/).length>=3,out=[part('Output'),part('Processing'),part('Input')].find(enough)||'';return out?out[0].toUpperCase()+out.slice(1):''}
  function rawSummaryOf(b){if(['service','server'].includes(b.kind)){const eps=Object.values((state.data?.board||{}).endpoints||{}).filter(e=>e.service===b.id);if(eps.length)return eps.slice(0,4).map(e=>`${e.method} ${e.path}`).join(' · ')}
    const l=b.meta?.lines,nf=b.meta?.nested?.files;return b.meta?.summary||b.meta?.description||(nf?`${nf} file${nf===1?'':'s'}`:'')||(l?`lines ${l[0]}–${l[1]}${b.meta?.file?` of ${b.meta.file.split('/').pop()}`:''}`:'')||b.path||b.meta?.language||''}
  /**
   * Input: b (object)
   * Output: string
   * Processing: The status badge for a block: AI-made (Atlas for the whiteboard AI), generated code, or verified.
   * Changed by: Claude Code
   * Date: 2026-12-14
   */
  function badgeOf(b){if(b.meta?.source==='ai')return `<span class="nest-badge ai">✦ ${esc({anthropic:'claude',user:'you',plovane:'Atlas'}[b.meta.by]||b.meta.by||'AI')}</span>`;if(['generated','new','unverified'].includes(b.status))return '<span class="nest-badge gen">Generated</span>';if(b.status==='missing')return '<span class="nest-badge gen">Missing</span>';return ''}
  /**
   * Input: name (string)
   * Output: number
   * Processing: A steady hue for an agent, so its chips look the same everywhere.
   * Changed by: Claude Code
   * Date: 2026-11-14
   */
  function agentHue(name){let h=0;for(const c of String(name))h=(h*31+c.charCodeAt(0))%360;return h}
  /**
   * Input: id (string), max (number)
   * Output: string
   * Processing: Chips for the agents that may reach a block: ✎ read-write, 👁 read only (#71).
   * Changed by: Claude Code
   * Date: 2026-11-14
   */
  function agentChips(id,max=3){if(window.PlovaneOverlays&&!window.PlovaneOverlays.isOn('agent_access'))return '';const who=Object.entries(state.data?.access?.[id]||{});if(!who.length)return '';
    const chip=([name,mode])=>`<span class="agent-chip ${mode==='read-write'?'rw':'ro'}" style="--hue:${agentHue(name)}" title="${esc(name)} can ${mode==='read-write'?'read and change':'read'} this">${mode==='read-write'?'✎':'👁'} ${esc(name)}</span>`;
    const extra=who.length>max?`<span class="agent-chip more" title="${esc(who.slice(max).map(([n,m])=>`${n}: ${m}`).join(', '))}">+${who.length-max}</span>`:'';
    return `<span class="agent-chips">${who.slice(0,max).map(chip).join('')}${extra}</span>`}
  /**
   * Input: none
   * Output: void
   * Processing: The top bar's agents connected to this whiteboard: one small face each, in the colour of its bubble, marked with what it may do.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function renderAgentStrip(){const host=$('#agent-strip');if(!host)return;const agents=(state.data?.board||state.data||{}).agents||{},names=Object.keys(agents).sort();
    if(!names.length){host.innerHTML='<button class="agent-strip-empty" data-action="agent-new" title="Add an AI agent">No agents</button>';return}
    host.innerHTML=names.map(name=>{const a=agents[name],grants=(a.grants||[]).filter(g=>g.mode!=='none'),rw=grants.some(g=>g.mode==='read-write')||(a.regions||[]).some(r=>r.mode==='read-write'),any=grants.length||(a.regions||[]).length;
      const where=[...grants.map(g=>`${g.mode} ${g.path==='.'||!g.path?'whole project':g.path}`),...(a.regions||[]).map(r=>`${r.mode} region on layer ${r.layer??'any'}`)].join('\n')||'no access yet';
      const studio=window.PlovaneStudio,hue=studio?.hueOf?studio.hueOf(name):agentHue(name),ini=studio?.initials?studio.initials(name):name.slice(0,2).toUpperCase();
      const access=any?(rw?'can read and change files':'can read files'):'has no access yet';
      return `<button class="agent-face ${any?(rw?'rw':'ro'):'none'}" style="--hue:${hue}" data-action="agent-access" data-agent="${esc(name)}" title="${esc(name)} ${access}\n${esc(where)}\nClick to change" aria-label="${esc(name)}: ${access}">${esc(ini)}<i aria-hidden="true">${any?(rw?'✎':'👁'):''}</i></button>`}).join('')}
  /**
   * Input: b (object), r (object)
   * Output: string
   * Processing: A small tile for a block seen inside its parent's card.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function tileHTML(b,r){const font=Math.min(r.w*.075,r.h*.24),n=childrenOf(b.id).length,hint=n?`${n} inside`:codeSource(b)?'{ } code':'',o=overlayOf(b);
    return `<div class="nest-tile ${esc(b.kind)}-tile${o.cls}" data-tile="${esc(b.id)}" title="${esc(o.tip)}" style="${o.style}--w:${r.w};left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px;font-size:${font}px"><b>${iconOf(b)} ${esc(window.PlovaneSections?.shortName?window.PlovaneSections.shortName(b):b.name||b.id)}${pinMark(b)}</b>${o.html}<small>${esc(hint)}</small>${agentChips(b.id,2)}</div>`}
  /**
   * Input: b (object)
   * Output: object
   * Processing: What the switched-on overlays draw on a block (overlays.js); nothing when it is not loaded.
   * Changed by: Claude Code
   * Date: 2026-11-22
   */
  function overlayOf(b){return window.PlovaneOverlays?.decorate(b)||{cls:'',style:'',html:'',tip:''}}
  /**
   * Input: actor (string)
   * Output: string
   * Processing: Who did something, as people read it: the whiteboard AI (id plovane) is Atlas.
   * Changed by: Claude Code
   * Date: 2026-12-14
   */
  function actorName(actor){return actor==='plovane'?'Atlas':actor}
  let cardZoom=0;  // the zoom an inner level is fitted at (render sets it while drawing one): cardHTML sizes titles and briefs for it
  /**
   * Input: name (string: a card's title), w (number: the card's width), z (number: the level's fitted zoom)
   * Output: number (font size, board units)
   * Processing: A title drawn about 14.5px on screen at the fitted zoom, but no bigger than lets its longest piece (split
   *   at "_", "-", "." and camelCase, as lod.js breaks titles) fit the card's width, so a word is never cut.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function titleFont(name,w,z){const piece=Math.max(4,...String(name||'').split(/\s+|(?<=[_\-])|(?=\.)|(?<=[a-z0-9])(?=[A-Z])/).map(p=>p.length));return Math.min(14.5/z,w*.86/(Math.min(piece,18)*.62))}
  /**
   * Input: lines (string[]: a file's code)
   * Output: string[] (names)
   * Processing: The file's outermost definitions (def, class, function, fn, func, fun, struct…, or a const bound to an
   *   arrow function), each once, public names before _private ones; text inside Python docstrings is skipped.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function topDefs(lines){const DEF=/^(\s*)(?:export\s+)?(?:default\s+)?(?:pub(?:\([^)]*\))?\s+)?(?:(?:public|private|protected|internal|static|abstract|final|open|override|suspend|inline|data|sealed)\s+)*(?:async\s+)?(?:def|class|function\*?|fn|func|fun|interface|struct|enum|trait|object)\s+(?:\([^)]*\)\s*)?([A-Za-z_$][\w$]*)/,ARROW=/^(\s*)(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)/;
    const found=[];let doc=false;for(const l of lines||[]){const q=(l.match(/"""|'''/g)||[]).length%2;if(doc){if(q)doc=false;continue}if(q){doc=true;continue}const m=DEF.exec(l)||ARROW.exec(l);if(m)found.push([m[1].replace(/\t/g,'    ').length,m[2]])}
    if(!found.length)return [];const min=Math.min(...found.map(f=>f[0])),seen=new Set(),names=found.filter(f=>f[0]===min&&!seen.has(f[1])&&seen.add(f[1])).map(f=>f[1]);return names.filter(n=>!n.startsWith('_')).concat(names.filter(n=>n.startsWith('_')))}
  /**
   * Input: b (object), r (object: the card), font (number: its title size), z (number: the level's fitted zoom),
   *   lines (string[] | null: its code, once fetched), kids (object[] | null: its children, for a folder or group)
   * Output: {head: number (the title band's height), style: string (CSS variables for the card), html: string}
   * Processing: What a file or function card on an inner level shows instead of a code preview too small to read: its
   *   whole summary (up to 4 lines, 5 above a signature) and, for a file, its top-level functions and classes as name chips, as many as fit
   *   ("+N more" after), or for a function its signature, or for a card whose preview tiles would be too small (kids
   *   given) the names of what it holds; all text about 12.5px on screen at the fitted zoom.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  /**
   * Input: name (string), font (number), w (number: the title line's width, same units)
   * Output: number (1 to 3)
   * Processing: How many lines a card title takes beside its icon (about 1.8em), broken as the page breaks it: a name
   *   with spaces at its spaces, a one-word name between its pieces (lod.js breakPieces); about 0.56em a bold letter.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function titleLines(name,font,w){const t=String(name||''),pieces=/\s/.test(t)?t.split(/(?<=\s)/):(window.PlovaneLod?.breakPieces?window.PlovaneLod.breakPieces(t):[t]);let lines=1,x=1.8*font;
    for(const p of pieces){const pw=p.trimEnd().length*.56*font;if(x+pw>w&&x>1.8*font+1e-6){lines++;x=0}x+=p.length*.56*font}return Math.min(3,lines)}
  /**
   * Input: lines (string[]: a function's code)
   * Output: string
   * Processing: Its parameters and return type as written, "(message: str, secret=False) -> str": the definition line
   *   (decorators and comments skipped) joined with the lines it runs on to until its brackets close, from its first "(";
   *   the trailing ":" or "{" goes.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function signatureOf(lines){const at=lines.findIndex(l=>l.trim()&&!/^\s*(@|#|\/\/|\/\*|\*)/.test(l));if(at<0)return '';let text='',depth=0;
    for(const l of lines.slice(at,at+8)){text+=(text?' ':'')+l.trim();for(const c of l){if('(['.includes(c))depth++;else if(')]'.includes(c))depth--}if(depth<=0&&text.includes('('))break}
    const open=text.indexOf('(');return (open<0?text:text.slice(open)).replace(/\s+/g,' ').replace(/\s*(=>)?\s*[:{]?\s*$/,'').replace(/\(\s+/g,'(').replace(/,?\s*\)/g,')')}
  /**
   * Input: kids (object[]: a card's children), inner (object: the box below its title), z (number: the level's fitted zoom)
   * Output: boolean
   * Processing: Whether every preview tile's title would be drawn at least 11.5px on screen at that zoom (lod.js
   *   titleFit, as lod.js sizes tiles); one too small and lod.js hides them all, so the card shows a brief instead.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function tilesReadable(kids,inner,z){const T=window.PlovaneLod?.titleFit;if(!T)return true;const cells=cellsOf(kids,inner);
    return cells.length===kids.length&&cells.every((c,i)=>{const name=String(window.PlovaneSections?.shortName?window.PlovaneSections.shortName(kids[i]):kids[i].name||kids[i].id),word=Math.max(0,...name.split(/\s+/).map(t=>t.length));return T(c.w,c.h,name.length,Math.min(c.w*.075,c.h*.24),word)*z>=11.5})}
  /**
   * Input: name (string), max (number: the most characters a chip on a row of its own holds)
   * Output: string (the name, a shorter form with "…" in its middle, or '' when not even 8 characters fit)
   * Processing: A definition name too long for its chip is cut in the middle at its camelCase, snake_case or space
   *   boundaries: as many leading pieces and its last piece as fit ("cancelScheduled…Async"), then more trailing
   *   pieces if they fit, or '' when not even its first piece fits; a name of one piece is cut between letters. Names
   *   of 14 characters or fewer are never cut.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function cutName(name,max){const t=String(name||'');if(t.length<=max||t.length<=14)return t;if(max<8)return '';
    const parts=t.split(/(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|(?<=[_\s-])/),last=parts.length-1,trim=h=>h.replace(/[_\s&,+-]+$/,'');
    const build=lastFirst=>{let head='',tail='',i=0,j=last;if(lastFirst&&j>0&&parts[j].length+5<=max)tail=parts[j--];
      while(i<=j&&trim(head+parts[i]).length+1+tail.length<=max)head+=parts[i++];
      while(j>=i&&head&&trim(head).length+1+tail.length+parts[j].length<=max)tail=parts[j--]+tail;return head?trim(head)+'…'+tail:''};
    const a=build(true),b=build(false),best=a&&a.length>=b.length*.75?a:b;if(best||last)return best;  // its last piece (Async, .kt) kept unless that loses a quarter of what shows; a name of pieces is never cut inside one
    const tail=t.slice(-Math.max(1,Math.floor((max-1)/3)));return t.slice(0,max-1-tail.length)+'…'+tail}
  function briefHTML(b,r,font,z,lines,kids=null){const S=12.5/z,pad=font*.8,title=b.meta?.chain?b.meta.chain.name:b.name||b.id,inW=r.w-2*pad,head=font*(.55+1.22*titleLines(title,font,inW)),H=r.h-head-S*.6-pad*.6,lineH=S*1.4;
    const sum=String(cardSum(b)||'').replace(/``?/g,''),isFile=b.kind==='file'&&!kids,defs=kids?kids.map(k=>String(window.PlovaneSections?.shortName?window.PlovaneSections.shortName(k):k.name||k.id)):isFile?topDefs(lines):[],sig=!isFile&&!kids&&lines?signatureOf(lines):'';
    const perLine=Math.max(8,inW/(S*.5)),sumNeed=sum?Math.ceil(sum.length/perLine):0,sumLines=Math.max(0,Math.min(sumNeed,kids?2:defs.length?3:Math.max(sig?2:1,Math.floor((H-(sig?2*lineH+S*.5:0))/lineH)),sig?5:4,Math.floor(H/lineH)));
    let out=sum&&sumLines?`<p style="-webkit-line-clamp:${sumLines}">${esc(sum)}</p>`:'';const room=H-sumLines*lineH-(sum&&sumLines?S*.5:0);
    if(sig&&room>=lineH)out+=`<pre style="-webkit-line-clamp:${Math.min(3,Math.floor(room/lineH))}">${esc(sig)}</pre>`;
    if(defs.length&&room>=S*1.75+2){const chipH=S*1.75+2,gap=S*.35,rows=Math.floor((room+gap)/(chipH+gap)),label=kids?`${defs.length} inside`:`${defs.length} definition${defs.length===1?'':'s'}`,cw=n=>(String(n).length*.6+1.1)*S,more=k=>`+${k} more`;
      const fitChars=Math.floor((inW/S-1.1)/.6),shownAs=defs.map(n=>cutName(n,fitChars));  // a name wider than the card is cut in its middle, not dropped
      let row=0,x=cw(label)/1.15+gap,shown=0,noLabel=false;  // the label is drawn in the UI font, a little narrower than the chips
      for(const n of shownAs){if(rows<1||!n)break;const w=cw(n),left=defs.length-shown-1,tail=left?cw(more(left))+gap:0;
        if(x+w+tail<=inW){x+=w+gap;shown++;continue}
        if(row+1<rows&&w<=inW){row++;x=w+gap;shown++;continue}
        // no row left and nothing shown yet: rather than the count alone, cut the first name to what is left beside the
        // label, or, when that keeps under 10 characters or much less than the row would, drop the label (its count stays
        // in "+N more" and the tooltip) and give the name the whole row
        if(!shown){const chars=px=>Math.floor((px/S-1.1)/.6),beside=chars(inW-x-tail)>=12?cutName(defs[0],chars(inW-x-tail)):'',alone=cutName(defs[0],chars(inW-tail));
          if(beside.length>=10&&beside.length>=alone.length*.75&&x+cw(beside)+tail<=inW){shownAs[0]=beside;x+=cw(beside)+gap;shown=1}
          else if(alone.length>=10&&cw(alone)+tail<=inW){shownAs[0]=alone;x=cw(alone)+gap;shown=1;noLabel=true}}
        break}
      // the last row must still hold "+N more": take chips back until it does
      while(shown<defs.length&&shown>0&&x+cw(more(defs.length-shown))>inW){shown--;x-=cw(shownAs[shown])+gap}
      out+=`<div class="nb-fns" style="max-height:${Math.max(chipH,room)}px"${noLabel?` title="${label}"`:''}>${noLabel?'':`<span class="nb-label">${label}</span>`}${defs.slice(0,shown).map((n,k)=>shownAs[k]===n?`<code>${esc(n)}</code>`:`<code title="${esc(n)}">${esc(shownAs[k])}</code>`).join('')}${shown&&shown<defs.length?`<span class="nb-more">${more(defs.length-shown)}</span>`:''}</div>`}
    else if(isFile&&lines&&!defs.length&&room>=lineH)out+=`<div class="nb-fns"><span class="nb-label">${lines.length} line${lines.length===1?'':'s'}, no functions</span></div>`;
    if(!out)out=`<p class="nb-muted">${lines?`${lines.length} lines`:'Loading…'}</p>`;
    return {head,style:`--nb-min:${12.2/z}px;`,html:`<div class="nest-brief" style="margin:${S*.6}px ${pad}px ${pad*.6}px;font-size:${S}px">${out}</div>`}}
  /**
   * Input: b (object), r (object)
   * Output: string
   * Processing: A card for a block inside the focus, with its own children (or code) previewed inside it, and its
   *             widgets (widgets.js) on it; a folded run of folders is titled by its last folder, the run said under it
   *             (cardSum).
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function cardHTML(b,r){let leafFn=fnLeaf(b);const kids=childrenOf(b.id),title=b.meta?.chain?b.meta.chain.name:b.name||b.id;let inner=leafFn?{...innerOf(r),head:r.h}:innerOf(r),font=leafFn?Math.min(r.w*.06,r.h*.16):inner.head*.34,inside='',brief=null;
    if(cardZoom&&leafFn&&codeSource(b)){leafFn=false;inner=innerOf(r);font=inner.head*.34}  // a function card in a grid cell shows its summary and signature (briefHTML), not a lone title
    if(cardZoom&&!leafFn){font=Math.max(font,titleFont(title,r.w,cardZoom));const src=!kids.length&&codeSource(b),lines=src?codeLines(src):null;
      if(src&&codeMetrics(inner,lines?lines.length:0).font*cardZoom<11)brief=briefHTML(b,r,font,cardZoom,lines);
      else if(kids.length&&!tilesReadable(kids,{...inner,y:r.y+Math.max(inner.head,font*2.9),h:r.h-Math.max(inner.head,font*2.9)},cardZoom))brief=briefHTML(b,r,font,cardZoom,null,kids);
      const head=brief?brief.head:Math.max(inner.head,font*(kids.length?2.9:1.9));if(head!==inner.head)inner={x:r.x,y:r.y+head,w:r.w,h:r.h-head,head}}
    if(leafFn||brief);
    else if(kids.length)cellsOf(kids,inner).forEach((cell,i)=>{inside+=tileHTML(kids[i],cell);nest.items.set(kids[i].id,{level:2,rect:cell,parent:b.id})});
    else if(codeSource(b))inside=codeHTML(codeSource(b),inner,false).html;
    else inside=`<div class="nest-empty" style="left:${inner.x}px;top:${inner.y+inner.h*.35}px;width:${inner.w}px;font-size:${font*.7}px">${esc(summaryOf(b)||b.kind)}</div>`;
    const o=overlayOf(b),w=window.PlovaneWidgets?.forBlock(b.id,font)||{cls:'',style:'',html:''};
    return `<article class="nest-card ${esc(b.kind)}-card${leafFn?' fn-leaf':''}${kids.length&&!leafFn&&!brief?' has-tiles':''}${brief?' has-brief':''} ${state.selected===b.id?'selected':''}${o.cls}${w.cls}" data-block="${esc(b.id)}" title="${esc(o.tip)}" style="${o.style}${w.style}${brief?brief.style:''}--w:${r.w};left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px"><header style="${brief?'':`height:${inner.head}px;`}font-size:${font}px"><span class="nest-icon">${iconOf(b)}</span><span class="nest-name">${esc(title)}</span>${pinMark(b)}${badgeOf(b)}${o.html}${agentChips(b.id)}${brief?'':`<small>${esc(cardSum(b)||b.kind)}</small>`}${cardSum(b)?`<span class="nest-sum">${esc(cardSum(b))}</span>`:''}</header>${brief?brief.html:''}${w.html}</article>${inside}`}
  /**
   * Input: none
   * Output: object
   * Processing: The block being looked at (top of the zoom path), dropping any that no longer exist. The path always starts at the open whiteboard's own top: the folder of a sub-whiteboard, else the whole project.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function focusEntry(){const all=boardBlocks(),v=$('#canvas-viewport'),root=rootOf(currentBoard());if(nest.stack[0]?.id!==root){const R=v?roomOf():{w:1000,h:600};nest.stack=[{id:root,w:FRAME_W,h:FRAME_W*Math.max(.3,Math.min(1,R.h/R.w))}]}  // shaped like the free room, so the top fits it edge to edge
    const bad=nest.stack.findIndex((e,i)=>i>0&&!all[e.id]);if(bad>0)nest.stack=nest.stack.slice(0,bad);return nest.stack[nest.stack.length-1]}
  /**
   * Input: none
   * Output: void
   * Processing: Redraw the focus frame, its cards, their tiles and the arrows between cards (the top of a project is split into sections by sections.js), then the widget strip; an empty board says what to do first. A file's code view is marked leaf-view (also a file with functions, while its lines are read one by one: live-view.js lineByLine), and the browser's history follows the level shown. A selected block that is gone is no longer selected.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function render(){if(!state.data)return;const top=focusEntry(),all=boardBlocks(),focus=top.id?all[top.id]:null,byLine=!!codeSource(focus)&&!!window.PlovaneLive?.lineByLine?.(focus),kids=byLine?[]:childrenOf(top.id);nest.items=new Map();nest.sectionHeaders=[];
    if(state.selected&&(!all[state.selected]||unseen(all[state.selected]))){state.selected=null;hidePopup()}
    // A file with nothing inside shows its functions (functions-view.js) once they arrive, its code only when it has none.
    const fnWait=!kids.length&&!byLine&&!!window.PlovaneFunctions?.pending?.(focus);
    let frame={x:0,y:0,w:top.w,h:top.h},inner=innerOf(frame),html='',leafCode=!kids.length&&!fnWait&&focus&&codeSource(focus);
    const shows=leafCode?'code':kids.length?'cards':'',turned=!!shows&&!!top.shows&&shows!==top.shows;if(shows)top.shows=shows;  // the same level changed between its cards and its code: drawn and fitted as new
    if(turned){const R=roomOf();top.h=top.w*Math.max(.3,Math.min(1,R.h/R.w));top.h0=top.codeFont=top.codeH=null}
    if(leafCode){if(top.h0==null)top.h0=top.h;const code=codeHTML(codeSource(focus),inner,true,innerOf({x:0,y:0,w:top.w,h:top.h0}));if(code.height){top.codeH=inner.head+code.height+inner.w*.03;top.h=Math.max(top.h,top.codeH);frame.h=top.h;if(!top.codeFont&&state.fitted)setTimeout(()=>{if(state.fitted&&focusEntry()===top)fit()},0);top.codeFont=code.font}html+=code.html}
    else if(kids.length&&!focus&&window.PlovaneSections){const board=state.data.board||state.data,edges=Object.values(board.arrows||{}).map(a=>[a.source??a.from,a.target??a.to]),R=roomOf();top.base=Math.round(FRAME_W*Math.max(.3,Math.min(1,R.h/R.w)));const rootHead=Math.min(frame.w*.065,top.base*.2);frame.h=top.base;inner={x:0,y:rootHead,w:frame.w,h:frame.h-rootHead,head:rootHead};  // the room-shaped frame sections.js fills; a slimmer title band than a zoomed-in level's
      const s=window.PlovaneSections.layout(kids,frame,inner,{childrenOf,cardHTML,esc,iconOf,summaryOf,badgeOf,overlayOf,fit:(id,list,max)=>ensureGroups(rawBlocks()).fit?.(id,list,max)||list,edgesAmong:levelEdges,selected:state.selected},edges);top.h=frame.h=Math.max(top.base,s.height);s.cards.forEach(c=>nest.items.set(c.id,{level:1,rect:c.rect}));nest.sectionHeaders=s.headers;html+=s.html}
    else if(kids.length&&kids.every(fnLeaf)){const c=compactCells(kids,top.w);top.h=frame.h=c.h;top.compact=true;inner=innerOf(frame);c.cells.forEach((cell,i)=>{nest.items.set(kids[i].id,{level:1,rect:cell});html+=cardHTML(kids[i],cell)})}
    else if(kids.length){if(window.PlovaneLayout?.levelHeight){top.h=frame.h=window.PlovaneLayout.levelHeight(top.w,roomOf());inner=innerOf(frame)}  // shaped like the window, not the card clicked (layout.js)
      const R=roomOf();cardZoom=Math.min(R.w/top.w,R.h/top.h);  // the zoom fit() draws this level at: cardHTML sizes titles and briefs for it
      try{cellsOf(kids,inner).forEach((cell,i)=>{nest.items.set(kids[i].id,{level:1,rect:cell});html+=cardHTML(kids[i],cell)})}finally{cardZoom=0}}
    else html+=`<div class="nest-empty big" style="left:0;top:${frame.h*.42}px;width:${frame.w}px;font-size:${frame.w/55}px">${fnWait?'Reading its functions…':focus?'Nothing inside this block yet.<br><button data-action="generate-blocks">✦ Generate blocks with AI</button>':state.emptyProject?`This folder has no code yet.<div class="empty-steps">Start by <button data-action="new-file">＋ creating a file</button>, or describe what to build in the box below and press ↑.<br><small>Already have code somewhere else? Open that folder instead: <code>plovane open --dir &lt;folder&gt;</code></small></div>`:tabs.active===MAIN_BOARD?'':'No project files on the board yet.<br><button data-action="import">Import project files</button>'}</div>`;
    top.leaf=!!leafCode;$('#canvas-viewport').classList.toggle('leaf-view',top.leaf);$('#canvas-viewport')?.classList.toggle('leaf-code',top.leaf);  // whiteboard.css hides the hint line over code
    const title=focus?`${iconOf(focus)} ${esc(focus.name||focus.id)}`:`▰ ${esc(projectName())}`,sub=focus?summaryOf(focus):'Double-click a block, or scroll over it, to zoom in';
    $('#blocks').innerHTML=`<section class="nest-frame ${leafCode?'code-frame':''}" style="width:${frame.w}px;height:${frame.h}px"><header style="height:${inner.head}px;font-size:${inner.head*.3}px"><b>${title}</b>${focus?badgeOf(focus)+overlayOf(focus).html+agentChips(focus.id,5):''}<small>${esc(sub)}</small></header></section>${html}`;
    drawArrows(frame);bindCards();kbMark();renderAgentStrip();renderCrumbs();renderFocusBar();renderMinimap();renderSidebar();applyCamera();window.PlovaneLive?.afterRender?.();if(byLine)growCode(top,inner);window.PlovaneOverlays?.afterRender?.();window.PlovaneWidgets?.renderStrip?.();window.PlovaneViewSetup?.afterRender?.();
    $('#change-count').textContent=state.log.length?`${state.log.length} recent ${state.log.length===1?'change':'changes'}`:'No changes yet';if(turned)fit();notePlace()}
  /**
   * Input: top (object: the level shown), inner (object: the part of it below the title)
   * Output: void
   * Processing: English that takes two lines makes the code box taller than its lines: the level grows with it, so its end can still be scrolled to.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function growCode(top,inner){const box=$('#blocks > .nest-code.with-english'),height=box?box.offsetTop+box.offsetHeight+inner.w*.03:0;if(!(height>top.codeH))return;top.codeH=height;if(height>top.h){top.h=height;$('#blocks > .nest-frame').style.height=`${height}px`}}
  /**
   * Input: frame (object)
   * Output: void
   * Processing: Arrows between the cards in view; an arrow to a block deeper inside goes to the card holding it
   *   (arrows.js). Arrows between the same two cards become one, labelled with its route, "N API routes" or "N imports"; a very short
   *   arrow (cards side by side) curves up so it can be seen and clicked; A->B and B->A are one line with a head at each end (arrows.js
   *   pairUp). With sections.js loaded, arrows are routed through the gaps instead.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function drawArrows(frame){const all=boardBlocks(),board=state.data.board||state.data,A=window.PlovaneArrows;
    const edge=(r,tx,ty)=>{const cx=r.x+r.w/2,cy=r.y+r.h/2,dx=tx-cx,dy=ty-cy,k=1/Math.max(Math.abs(dx)/(r.w/2)||0,Math.abs(dy)/(r.h/2)||0,1e-6);return [cx+dx*Math.min(k,1),cy+dy*Math.min(k,1)]};
    const arrows=levelArrows();  // + calls inside files (functions-view.js)
    // Each end climbs to the card drawn at this level; same-pair arrows merge into one counted arrow.
    const merged=A.merge(arrows,id=>all[id]?drawnParent(all[id]):null,id=>!!all[id]&&nest.items.get(id)?.level===1);
    const groups=new Map(merged.map(g=>[g.s+'>'+g.t,{...g,ids:g.arrows.map(a=>a.id),detail:[...new Set(g.arrows.flatMap(a=>a.meta?.detail||[]))]}]));
    if(window.PlovaneSections){const list=[...groups.values()].map(g=>{const {s,t,first:a,endpoints,detail,ids,count}=g;return {s,t,detail,ids,count,cls:`${a.type||'calls'} ${a.status||''}`,tag:`data-endpoint="${esc(endpoints.join('|'))}" data-source="${esc(s)}" data-target="${esc(t)}"`,label:A.label(g)}});
      $('#connections').setAttribute('width',frame.w);$('#connections').setAttribute('height',frame.h);
      $('#connections').innerHTML=window.PlovaneSections.arrows(list,id=>nest.items.get(id).rect,frame,nest.sectionHeaders||[])+`<defs><marker id="arrowhead" markerWidth="7" markerHeight="7" refX="5" refY="3" orient="auto"><path d="M0,0 L0,6 L6,3 z" fill="#8a82c4"/></marker></defs>`;return}
    // A->B and B->A become one line with a head at each end and one label ("14 imports · 8 back"), as sections.js draws them.
    const pairs=A.pairUp?A.pairUp([...groups.values()].map(g=>({...g,label:A.label(g)}))):[...groups.values()].map(g=>({...g,label:A.label(g)}));
    const paths=pairs.map(g=>{const {s,t,first:a,label}=g,endpoints=g.both&&g.back?[...g.endpoints,...g.back.endpoints]:g.endpoints,R=nest.items.get(s).rect,B=nest.items.get(t).rect,[x1,y1]=edge(R,B.x+B.w/2,B.y+B.h/2),[x2,y2]=edge(B,R.x+R.w/2,R.y+R.h/2),bulge=Math.hypot(x2-x1,y2-y1)<frame.w*.05?frame.w*.035:0,cx=(x1+x2)/2,cy=(y1+y2)/2-bulge;
      const tag=`data-endpoint="${esc(endpoints.join('|'))}" data-source="${esc(s)}" data-target="${esc(t)}" data-count="${g.count}"`;return `<path class="${esc(a.type||'calls')} ${esc(a.status||'')}" ${tag} d="${bulge?`M ${x1} ${y1} Q ${cx} ${cy-bulge} ${x2} ${y2}`:`M ${x1} ${y1} L ${x2} ${y2}`}"${g.both?' marker-start="url(#arrowhead-start)"':''} marker-end="url(#arrowhead)"/><text ${tag} x="${cx}" y="${cy-frame.w/250}" text-anchor="middle" style="font-size:${frame.w/130}px">${esc(label)}</text>`}).join('');
    $('#connections').setAttribute('width',frame.w);$('#connections').setAttribute('height',frame.h);
    $('#connections').innerHTML=paths+`<defs><marker id="arrowhead" markerWidth="7" markerHeight="7" refX="5" refY="3" orient="auto"><path d="M0,0 L0,6 L6,3 z" fill="#aaa3ca"/></marker><marker id="arrowhead-start" markerWidth="7" markerHeight="7" refX="5" refY="3" orient="auto-start-reverse"><path d="M0,0 L0,6 L6,3 z" fill="#aaa3ca"/></marker></defs>`}
  /**
   * Input: none
   * Output: void
   * Processing: Click selects a card, double-click zooms into it (or into the tile clicked).
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function bindCards(){$$('#blocks .nest-card').forEach(n=>{n.addEventListener('click',e=>{e.stopPropagation();if(e.detail>1)return;state.selected=n.dataset.block;$$('#blocks .nest-card').forEach(x=>x.classList.toggle('selected',x===n));showSelection(n);if(!boardBlocks()[n.dataset.block]?.meta?.virtual)openPanelSoon(n.dataset.block)});n.addEventListener('dblclick',e=>{e.stopPropagation();clearTimeout(openPanelSoon.timer);if(enterable(n.dataset.block))window.PlovaneOpen?.close?.();flyInto(n.dataset.block)})});
    $$('#blocks .nest-tile').forEach(n=>{n.addEventListener('click',e=>{e.stopPropagation();if(e.detail>1)return;const parent=nest.items.get(n.dataset.tile)?.parent;state.selected=n.dataset.tile;const card=parent&&$(`#blocks .nest-card[data-block="${CSS.escape(parent)}"]`);if(card)showSelection(card,n.dataset.tile);openPanelSoon(n.dataset.tile)});n.addEventListener('dblclick',e=>{e.stopPropagation();clearTimeout(openPanelSoon.timer);if(openFunction(n.dataset.tile))return;if(enterable(n.dataset.tile))window.PlovaneOpen?.close?.();flyTo(n.dataset.tile)})})}
  // The blocks by keyboard: the board is one Tab stop, the arrow keys mark a block on the open level (kb.id), and the mark
  // is put on again after every redraw. The focus itself stays on the board, so a redraw can never lose it.
  const kb={id:null,level:null,on:false};
  /**
   * Input: none
   * Output: {id, rect}[]
   * Processing: The cards of the open level, with their place in it.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function kbCards(){return [...nest.items].filter(([,it])=>it.level===1).map(([id,it])=>({id,rect:it.rect}))}
  /**
   * Input: none
   * Output: void
   * Processing: Show which block the keyboard is on: a ring, and its name for a screen reader. Going up a level it is on the block just left; on another level, or when that block is gone, on none until an arrow key is pressed.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function kbMark(){const vp=$('#canvas-viewport'),level=nest.stack[nest.stack.length-1]?.id??null;$$('#blocks .kb-at').forEach(n=>{n.classList.remove('kb-at');n.removeAttribute('id');n.removeAttribute('aria-label')});vp.removeAttribute('aria-activedescendant');
    if(level!==kb.level){const left=[kb.level,chainCache.absorbed.get(kb.level)].find(id=>id&&nest.items.get(id)?.level===1);kb.id=left||null;kb.level=level}
    if(!kb.on||document.activeElement!==vp||!kb.id)return;const node=$(`#blocks .nest-card[data-block="${CSS.escape(kb.id)}"]`),b=boardBlocks()[kb.id];if(!node||!b){kb.id=null;return}
    node.classList.add('kb-at');node.id='kb-block';node.setAttribute('aria-label',[b.name||b.id,b.kind,cardSum(b)].filter(Boolean).join(', '));vp.setAttribute('aria-activedescendant','kb-block')}
  /**
   * Input: key (string: an arrow key)
   * Output: string | null (a block id)
   * Processing: The nearest card on that side of the marked one. Left and right stay in the row while it goes on; up and down like the same column best. With none marked: the selected card, else the first one.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function kbNext(key){const cards=kbCards(),from=cards.find(c=>c.id===kb.id);if(!from)return (cards.find(c=>c.id===state.selected)||cards.sort((a,b)=>a.rect.y-b.rect.y||a.rect.x-b.rect.x)[0])?.id||null;
    const flat=key==='ArrowLeft'||key==='ArrowRight',ahead=key==='ArrowRight'||key==='ArrowDown'?1:-1,[p,q,w,h]=flat?['x','y','w','h']:['y','x','h','w'],F=from.rect;let best=null;
    for(const {id,rect:r} of cards){const far=((r[p]+r[w]/2)-(F[p]+F[w]/2))*ahead;if(id===kb.id||far<=1)continue;const off=Math.max(0,r[q]-(F[q]+F[h]),F[q]-(r[q]+r[h])),lean=Math.abs(r[q]+r[h]/2-F[q]-F[h]/2),score=far+off*4+lean*.5+(flat&&!(r[q]<F[q]+F[h]&&r[q]+r[h]>F[q])?1e6:0);if(!best||score<best.score)best={id,score}}
    return best?.id||kb.id}
  /**
   * Input: none
   * Output: void
   * Processing: Move the board just enough to show the marked card, clear of the bars and panels over it.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function kbShow(){const r=nest.items.get(kb.id)?.rect;if(!r)return;const v=viewSize(),R=freeRoom(),s=state.scale,by=(at,size,lo,hi)=>size>hi-lo||at<lo?lo-at:at+size>hi?hi-at-size:0,dx=by(state.x+r.x*s,r.w*s,R.l,v.w-R.r),dy=by(state.y+r.y*s,r.h*s,R.t,v.h-R.b);
    if(Math.abs(dx)<1&&Math.abs(dy)<1)return;state.fitted=false;nest.target=null;state.x+=dx;state.y+=dy;applyCamera()}
  /**
   * Input: e (KeyboardEvent, on the board itself)
   * Output: boolean: whether the key was used
   * Processing: The arrow keys move between the blocks, Enter does what a click on one does, and Shift+Enter zooms in as a double-click does.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function kbKey(e){if(e.target!==$('#canvas-viewport')||e.metaKey||e.ctrlKey||e.altKey)return false;
    if(/^Arrow(Left|Right|Up|Down)$/.test(e.key)&&!e.shiftKey){const cards=kbCards();if(!cards.length)return false;if(nest.blend||nest.pendingEnter)return true;if(!kb.on){kb.on=true;if(!cards.some(c=>c.id===kb.id))kb.id=null}kb.id=kbNext(e.key);kbMark();kbShow();return true}
    if(e.key!=='Enter'||!kb.on||!kb.id)return false;if(e.repeat)return true;const id=kb.id;
    if(!e.shiftKey){$('#blocks .kb-at')?.click();return true}
    clearTimeout(openPanelSoon.timer);hidePopup();window.PlovaneOpen?.close?.();flyInto(id);return true}
  {const vp=$('#canvas-viewport');vp.addEventListener('focus',()=>{if(vp.matches(':focus-visible'))kb.on=true;kbMark()});vp.addEventListener('blur',()=>kbMark());window.addEventListener('pointerdown',()=>{kb.on=false;kb.id=null;kbMark()},true)}
  /**
   * Input: id (string)
   * Output: void
   * Processing: Open the detail panel for a clicked block. A block you can zoom into waits a moment first, so the
   *   first click of a double-click (zoom in) never opens the panel over the board.
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function openPanelSoon(id){clearTimeout(openPanelSoon.timer);if(!enterable(id)){window.PlovaneOpen?.open(id);return}openPanelSoon.timer=setTimeout(()=>{if(state.selected===id)window.PlovaneOpen?.open(id)},280)}
  /**
   * Input: none
   * Output: void
   * Processing: The zoom path as clickable breadcrumbs.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  // At the top of the main whiteboard the trail would only repeat the active tab, so it stays empty until you zoom in.
  function renderCrumbs(){const all=boardBlocks(),chain=boardChain(boards.active).slice(0,-1);if(!chain.length&&nest.stack.length<=1&&!currentBoard().parent){$('#breadcrumbs').innerHTML='';return}const parents=chain.map(b=>`<button class="crumb board-crumb" data-action="switch-board" data-board="${esc(b.id)}" title="Switch to ${esc(boardName(b))}">▦ ${esc(boardName(b))}</button><span class="crumb-sep" aria-hidden="true">›</span>`).join('');$('#breadcrumbs').innerHTML=parents+nest.stack.map((e,i)=>{const name=e.id?(all[e.id]?.name||e.id):rootTitle(),last=i===nest.stack.length-1;return `${i?'<span class="crumb-sep" aria-hidden="true">›</span>':''}<button class="crumb ${last?'current':''}${!i&&currentBoard().parent?' board-crumb':''}" data-action="crumb" data-crumb="${i}" title="${last?'Fit this level':`Fly back to ${esc(name)}`}"${last?' aria-current="location"':''}>${!i&&currentBoard().parent?'▦ ':''}${esc(name)}</button>`}).join('');showCrumb()}
  /**
   * Input: none
   * Output: void
   * Processing: Scroll the path so the open level's name is in view, also when the bar gets narrower; the wheel scrolls to the levels above it.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function showCrumb(){const path=$('#breadcrumbs');path.scrollLeft=path.scrollWidth;if(showCrumb.watching)return;showCrumb.watching=true;
    new ResizeObserver(()=>{path.scrollLeft=path.scrollWidth}).observe(path);path.addEventListener('wheel',e=>{path.scrollLeft+=e.deltaY},{passive:true})}
  /**
   * Input: none
   * Output: void
   * Processing: The bar over the canvas naming the focus and offering what can be done with it (not opening the sub-whiteboard that is already open).
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function renderFocusBar(){const top=nest.stack[nest.stack.length-1],b=top?.id?boardBlocks()[top.id]:null,bar=$('#focus-bar');if(!bar)return;const src=b&&(b.path||b.meta?.file),code=b&&(codeSource(b)||b.kind==='file'),folderSub=b&&b.kind==='folder'&&subboardFor(b.id);const canLeave=nest.stack.length>1||!!currentBoard().parent;
    bar.innerHTML=`${canLeave?'<button data-action="zoom-up" title="Up one level (Esc)">↑ Up</button>':''}<span class="focus-name">${b?`${iconOf(b)} ${esc(b.name)}`:'▰ '+esc(rootTitle())}</span>${b&&b.kind==='folder'&&!folderSub?'<button data-action="make-subboard" title="Turn this folder into its own whiteboard (kept in this browser). Zoom in to open it; zoom out past the root to leave.">▦ Make sub-whiteboard</button>':''}${folderSub&&folderSub.id!==boards.active?`<button data-action="open-subboard" data-board="${esc(folderSub.id)}" title="Open the sub-whiteboard for this folder">▦ Open ${esc(folderSub.name)}</button>`:''}${b&&src&&b.kind!=='folder'?'<button data-action="generate-blocks" title="Let Claude or DeepSeek group this code into blocks">✦ AI blocks</button>':''}${b&&b.kind==='folder'?'<button data-action="generate-blocks" title="Outline every file in this folder">✦ AI blocks for folder</button>':''}${b&&b.kind==='file'?'<button data-action="split-functions" title="One block per function, no AI needed">ƒ Functions</button>':''}${code?'<button data-action="edit-code" title="Open the code to read or edit">✎ Edit code</button>':''}${b&&!b.meta?.virtual?'<button data-action="focus-info">ⓘ</button>':''}`}
  /**
   * Input: none
   * Output: object
   * Processing: The canvas size, as last measured by the ResizeObserver (reading it never forces a layout).
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  let viewCache=null;
  function viewSize(){if(viewCache)return viewCache;const v=$('#canvas-viewport');return {w:v.clientWidth||1000,h:v.clientHeight||600}}
  /**
   * Input: fresh (boolean, optional: the view was fitted, so what shows does not depend on the zoom before it)
   * Output: void
   * Processing: Put the camera on screen: transform, fade level, which text is big enough to show (lod.js; a card's
   *   summary only where its tiles are not shown, tileSummaries), grid and minimap window; the actions of a clicked block move with its card (placeSelection).
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function applyCamera(fresh=false){const world=$('#canvas-world');world.style.transform=`translate(${state.x}px,${state.y}px) scale(${state.scale})`;world.style.setProperty('--z',state.scale);window.PlovaneLod?.apply(state.scale,fresh===true);tileSummaries();updateGrid();updateMiniView();placeSelection();nest.blendSync?.()}
  /**
   * Input: none
   * Output: void
   * Processing: A card showing its preview tiles keeps its one-line summary (title-only mode, lod.css) out of the way:
   *   centred under its name it was drawn under the tiles ("Helpers of main"); it comes back once the tiles give way to
   *   "N inside" (lod-collapsed). Only cards whose state changed are touched.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function tileSummaries(){for(const card of document.querySelectorAll('#blocks > .nest-card.has-tiles')){const show=card.classList.contains('lod-collapsed')?'1':'0';if(card.dataset.sumShown===show)continue;card.dataset.sumShown=show;const sum=card.querySelector(':scope > header > .nest-sum');if(sum)sum.style.display=show==='1'?'':'none'}}
  /**
   * Input: none
   * Output: void
   * Processing: Kept for callers that move the camera directly (panning).
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function applyTransform(){nest.target=null;applyCamera()}
  /**
   * Input: s (number)
   * Output: number
   * Processing: Keep the zoom where the focus is still findable and code still readable (a folder
   *   stops at 8x the screen, or once its smallest card fills the screen, so zooming into a gap cannot run away).
   *   The smallest zoom is always below the fitted one, however tall the board is.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function clampScale(s){const top=focusEntry(),v=viewSize(),canLeave=nest.stack.length>1||!!currentBoard().parent,fits=fitGoal().scale,min=canLeave?1e-6:Math.min(v.w*.25/top.w,fits*.5),smallest=Math.min(...[...nest.items.values()].filter(it=>it.level===1).map(it=>it.rect.w),top.w),max=top.leaf?40/(top.w/95):Math.max(v.w*8/top.w,v.w*1.2/smallest);return Math.max(min,Math.min(max,s))}
  /**
   * Input: f (number), dx (number), dy (number)
   * Output: void
   * Processing: Change world units under the camera (and its target) without moving anything on screen.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function remap(f,ox,oy){for(const c of [state,nest.target]){if(!c)continue;c.x+=ox*c.scale;c.y+=oy*c.scale;c.scale/=f}}
  /**
   * Input: id (string), rect (object)
   * Output: void
   * Processing: Make a card the focus, keeping it exactly where it is on screen; a file, or a folder that
   *   ends up partly off screen (or a function level, drawn shorter than the card was, or one whose top, with its
   *   big title, is under the bars and the focus bar), then glides to fit the screen. A folder with a sub-whiteboard
   *   opens that; the whiteboard around it is marked as left in the middle of a zoom (switchBoard).
   * Changed by: Claude
   * Date: 2026-12-25
   */
  function enter(id,rect){const sub=subboardFor(id);if(sub&&sub.id!==boards.active){const outer=boards.active;switchBoard(sub.id);if(boards.active!==outer){boards.views[outer].zoomedIn=true;saveBoards()}toast(`Entered ${sub.name} whiteboard. Zoom out past the root to return.`);return}const f=FRAME_W/rect.w;remap(f,rect.x,rect.y);nest.stack.push({id,w:FRAME_W,h:rect.h*f});state.selected=null;hidePopup();render();fadeIn();const v=viewSize(),top=focusEntry(),x0=state.x,x1=state.x+top.w*state.scale;if(top.leaf||top.compact||Math.abs(top.h-rect.h*f)>rect.h*f*.08||x0<-v.w*.05||x1>v.w*1.05||state.y+top.h*state.scale<v.h*.3||state.y>v.h*.5||state.y<freeRoom().t-2)fit(true)}
  /**
   * Input: none
   * Output: boolean
   * Processing: Go up to the parent, keeping the old focus where it is on screen; from the top of a sub-whiteboard, back to the whiteboard around it.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function leave(){if(nest.stack.length<2){const cb=currentBoard();if(cb.parent){switchBoard(liveBoard(cb.parent).id,{back:true});toast(`Back to ${boardName(currentBoard())}.`);return true}return false}const child=nest.stack.pop();render();const it=nest.items.get(child.id);if(!it){fit();return true}const r=it.rect,f=child.w/r.w;for(const c of [state,nest.target]){if(!c)continue;c.scale*=f;c.x-=r.x*c.scale;c.y-=r.y*c.scale}hidePopup();render();fadeIn();return true}
  /**
   * Input: k (number: index in the zoom path)
   * Output: void
   * Processing: Fly back to a level of the zoom path (a breadcrumb): climb out level by level keeping the picture where it
   *   is (as leave does), then zoom smoothly out to fit that level; the current level just fits again.
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function flyBack(k){k=Math.max(0,Math.min(k,nest.stack.length-1));if(k<nest.stack.length-1&&blendOK()&&blendOut(k))return;state.selected=null;hidePopup();nest.pendingEnter=null;
    while(nest.stack.length>k+1){const child=nest.stack.pop();render();const it=nest.items.get(child.id);if(!it)continue;const r=it.rect,f=child.w/r.w;for(const c of [state,nest.target]){if(!c)continue;c.scale*=f;c.x-=r.x*c.scale;c.y-=r.y*c.scale}}
    render();applyCamera();fadeIn();fit(true)}
  /**
   * Input: none
   * Output: boolean
   * Processing: Level changes blend (zoom-blend.js) unless the system asks for less motion.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function blendOK(){return !!window.PlovaneBlend&&!reducedMotion()}
  /**
   * Input: none
   * Output: void
   * Processing: Jump a running level blend to its end (new input comes first).
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function endBlend(){const b=nest.blend;nest.blend=null;b?.finish()}
  /**
   * Input: above (boolean: drawn over the live board)
   * Output: Element
   * Processing: A still copy of the board as drawn now (the "ghost"), placed after the live world so the live #blocks is
   *   still the one found by id; under it (going in) the live world is lifted above it for the blend.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function ghostWorld(above){const w=$('#canvas-world'),g=w.cloneNode(true);g.removeAttribute('id');g.classList.add('wb-ghost');g.setAttribute('aria-hidden','true');g.querySelector('#blocks')?.classList.remove('nest-fade');$('#blocks').classList.remove('nest-fade');if(!above){w.style.zIndex='1';g.style.zIndex='0'}w.after(g);return g}
  const camCss=c=>`translate(${c.x}px,${c.y}px) scale(${c.scale})`,styleRect=el=>({x:parseFloat(el.style.left)||0,y:parseFloat(el.style.top)||0,w:parseFloat(el.style.width)||el.offsetWidth,h:parseFloat(el.style.height)||el.offsetHeight});
  // Input: el (a tile), R (its card's rect)  Output: CSS transform-origin: the card's centre, so the tile moves with its card
  const tileOrigin=(el,R)=>{const t=styleRect(el);return `${R.x+R.w/2-t.x}px ${R.y+R.h/2-t.y}px`};
  /**
   * Input: ghost (Element), m (map), parts (array), from, to (cameras; to null: the wheel drives it), anchor, progress
   * Output: void
   * Processing: Start the blend; at its end the ghost goes and the camera rests on the level as fitted then (not as at
   *   the start: a file's function cards arriving mid-blend change the level's height).
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function runBlend(ghost,sync,spec){const world=$('#canvas-world');world.classList.add('wb-blending');nest.blendSync=()=>sync(ghost);
    const b=window.PlovaneBlend.run({...spec,setCamera:c=>{state.x=c.x;state.y=c.y;state.scale=c.scale;applyCamera()},onEnd(){ghost.remove();world.style.zIndex='';world.classList.remove('wb-blending');nest.blendSync=null;if(nest.blend===b)nest.blend=null;if(spec.to){Object.assign(state,fitGoal());state.fitted=true}applyCamera()}});  // the fit as of now: a level whose cards came in mid-blend (a file's functions) is taller or shorter than when it began
    b.follow=!spec.to;nest.blend=b.active()?b:null;applyCamera()}
  /**
   * Input: id (string: a level-1 card), it (its item)
   * Output: boolean (false: not blended, the caller enters as before)
   * Processing: Double-click into a card as one zoom: the old board stays (ghost, underneath) while the new level, drawn
   *   inside the card, grows to fill the screen; the card's title fades, its tiles become the new cards (each starts on its
   *   tile), the rest of the old board fades as it leaves the screen (zoom-blend.js schedule 'in').
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function blendIn(id,it){const B=window.PlovaneBlend,sub=subboardFor(id);if(sub&&sub.id!==boards.active)return false;endBlend();
    cancelAnimationFrame(nest.anim);nest.anim=0;nest.target=null;nest.pendingEnter=null;
    const C0={x:state.x,y:state.y,scale:state.scale},r=it.rect,tiles=new Map();
    for(const t of $$('#canvas-world > #blocks > .nest-tile')){if(nest.items.get(t.dataset.tile)?.parent!==id)continue;const b=t.getBoundingClientRect();if(b.width>1&&b.height>1)tiles.set(t.dataset.tile,b)}
    const ghost=ghostWorld(false);nest.stack.push({id,w:FRAME_W,h:r.h*FRAME_W/r.w});state.selected=null;hidePopup();render();
    const top=focusEntry(),m=B.containMap(r,{w:top.w,h:top.h},top.leaf),from=B.innerCam(C0,m),to=fitGoal(),S=B.schedule('in'),parts=[],vp=$('#canvas-viewport'),V=vp.getBoundingClientRect(),ox=V.left+vp.clientLeft,oy=V.top+vp.clientTop;
    const gCard=ghost.querySelector(`#blocks > .nest-card[data-block="${CSS.escape(id)}"]`),gHead=gCard?.querySelector(':scope > header');
    if(gHead)parts.push({el:gHead,w:S.ghostHead});if(gCard)parts.push({el:gCard,w:S.ghostCard});
    for(const t of ghost.querySelectorAll('#blocks > .nest-tile'))if(tiles.has(t.dataset.tile))parts.push({el:t,w:S.ghostTiles});
    parts.push({el:ghost,w:S.ghost});
    const moves=new Map(),live=$$('#canvas-world > #blocks > *');
    for(const el of live){const kid=el.classList.contains('nest-card')&&el.dataset.block,t=kid&&tiles.get(kid),R=kid&&nest.items.get(kid)?.rect;
      if(el.classList.contains('nest-frame'))parts.push({el,w:S.liveFrame});
      else if(t&&R)moves.set(kid,{el,R,w:S.liveTiled,flip:B.flipFrom({x:(t.left-ox-from.x)/from.scale,y:(t.top-oy-from.y)/from.scale,w:t.width/from.scale,h:t.height/from.scale},R)});  // starts on its tile
      else if(kid&&R)moves.set(kid,{el,R,w:S.liveCard,flip:{dx:0,dy:0,s:.85}});
      else if(!el.dataset.tile)parts.push({el,w:S.liveOther})}
    for(const mv of moves.values())parts.push(mv);
    for(const el of live){const mv=el.dataset.tile&&moves.get(nest.items.get(el.dataset.tile)?.parent);if(el.dataset.tile)parts.push(mv?{el,w:mv.w,flip:mv.flip,origin:tileOrigin(el,mv.R)}:{el,w:S.liveOther})}  // a card's tiles move with it
    parts.push({el:$('#connections'),w:S.liveArrows});
    state.fitted=true;runBlend(ghost,g=>{g.style.transform=camCss(B.outerCam(state,m))},{from,to,anchor:{x:top.w/2,y:top.leaf?0:top.h/2},parts});return true}
  /**
   * Input: k (number: the level to go back to), follow (boolean: the wheel zoomed out past the level)
   * Output: boolean (false: not blended)
   * Processing: Back out as one zoom: the level left stays drawn (ghost, on top) and shrinks into its card on the level
   *   shown, its cards landing on that card's tiles while the card's title fades back in (zoom-blend.js schedule 'out').
   *   A breadcrumb or "up" eases to the fitted level; the wheel keeps the camera and the blend follows the zoom.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function blendOut(k,follow=false){const B=window.PlovaneBlend;endBlend();if(k>=nest.stack.length-1)return false;
    cancelAnimationFrame(nest.anim);nest.anim=0;nest.pendingEnter=null;if(!follow)nest.target=null;state.selected=null;hidePopup();
    const C0={x:state.x,y:state.y,scale:state.scale},ghost=ghostWorld(true),deepest=nest.stack[nest.stack.length-1].id,owner=new Map([...nest.items].map(([tid,v])=>[tid,v.parent]));let m={k:1,ox:0,oy:0},card=null,popped=0;
    while(nest.stack.length>k+1){const child=nest.stack.pop();popped++;render();const it=nest.items.get(child.id);if(!it){ghost.remove();applyCamera();fadeIn();fit(true);return true}m=B.compose(B.containMap(it.rect,{w:child.w,h:child.h},child.leaf),m);card=child.id}
    const from=B.outerCam(C0,m),S=B.schedule('out'),parts=[];Object.assign(state,from);if(nest.target)nest.target=B.outerCam(nest.target,m);
    const moves=new Map(),gEls=[...ghost.querySelectorAll('#blocks > *')];
    for(const el of gEls){const kid=el.classList.contains('nest-card')&&el.dataset.block,t=popped===1&&kid&&nest.items.get(kid);
      if(el.classList.contains('nest-frame'))parts.push({el,w:S.ghostFrame});
      else if(t&&t.parent===deepest){const T=t.rect,R=styleRect(el);moves.set(kid,{el,R,w:S.ghostTiled,back:true,flipWin:[0,.9],flip:B.flipFrom({x:(T.x-m.ox)/m.k,y:(T.y-m.oy)/m.k,w:T.w/m.k,h:T.h/m.k},R)})}  // lands on its tile
      else if(kid)parts.push({el,w:S.ghostCard});
      else if(!el.dataset.tile)parts.push({el,w:S.ghostOther})}
    for(const mv of moves.values())parts.push(mv);
    for(const el of gEls){const mv=el.dataset.tile&&moves.get(owner.get(el.dataset.tile));if(el.dataset.tile)parts.push(mv?{el,w:mv.w,back:true,flipWin:mv.flipWin,flip:mv.flip,origin:tileOrigin(el,mv.R)}:{el,w:S.ghostCard})}
    const gArrows=ghost.querySelector('#connections');if(gArrows)parts.push({el:gArrows,w:S.ghostArrows});
    for(const el of $$('#canvas-world > #blocks > *')){if(el.dataset.block===card){const h=el.querySelector(':scope > header');if(h)parts.push({el:h,w:S.liveHead});continue}if(el.dataset.tile&&nest.items.get(el.dataset.tile)?.parent===card){parts.push({el,w:S.liveTiles});continue}parts.push({el,w:S.liveOther})}
    parts.push({el:$('#connections'),w:S.liveArrows});
    const top=focusEntry(),sAt=from.scale;state.fitted=!follow;
    runBlend(ghost,g=>{g.style.transform=camCss(B.innerCam(state,m))},follow?{from,to:null,parts,progress:()=>B.zoomProgress(sAt,state.scale)}:{from,to:fitGoal(),anchor:{x:top.w/2,y:top.h/2},parts});
    if(follow&&!nest.anim&&nest.target)nest.anim=requestAnimationFrame(stepCamera);return true}
  /**
   * Input: none
   * Output: void
   * Processing: Blend new boxes in after the focus changes.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function fadeIn(){const b=$('#blocks');b.classList.remove('nest-fade');void b.offsetWidth;b.classList.add('nest-fade')}
  /**
   * Input: dir (number)
   * Output: void
   * Processing: After zooming, enter the card under the pointer (or one right beside it, when the pointer is over
   *   a gap) once it fills most of the screen, or leave once the frame is small. Only a person's own zoom
   *   (nest.anchor) enters a card; the camera gliding to fit does not. While one scroll goes on, the card entered is the
   *   one holding what was pointed at when it began (nest.aim), whatever a new level's layout put under the pointer.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function checkDepth(dir){const v=viewSize(),top=focusEntry(),canLeave=nest.stack.length>1||!!currentBoard().parent;
    if(dir<0&&canLeave&&top.w*state.scale<LEAVE_AT*v.w&&(top.leaf||top.h*state.scale<LEAVE_AT*v.h)){if(!(nest.stack.length>1&&blendOK()&&blendOut(nest.stack.length-2,true)))leave();return}
    if(dir<=0||!nest.anchor)return;
    const wx=(nest.anchor[0]-state.x)/state.scale,wy=(nest.anchor[1]-state.y)/state.scale;let best=null,bestGap=Infinity;
    for(const [id,it] of nest.items){if(it.level!==1)continue;const r=it.rect,gap=Math.hypot(Math.max(r.x-wx,0,wx-r.x-r.w),Math.max(r.y-wy,0,wy-r.y-r.h));if(gap<bestGap&&gap<r.w/2){best=[id,r];bestGap=gap}}
    const aimed=nest.aim&&aimedItem(1);if(aimed)best=[aimed.id,aimed.it.rect];
    if(best&&enterable(best[0])&&(best[1].w*state.scale>ENTER_AT*v.w||best[1].h*state.scale>ENTER_AT*v.h)){nest.anchor=null;enter(...best);nest.hold=!!focusEntry().leaf}
  }
  /**
   * Input: none
   * Output: boolean
   * Processing: Whether the system asks for less motion (then zoom jumps instead of easing).
   * Changed by: Claude Code
   * Date: 2026-11-13
   */
  function reducedMotion(){return !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches}
  /**
   * Input: view ({x, y, scale})
   * Output: object (the same view)
   * Processing: Keep a file's code on screen: scrolling stops at its first and last line (not at the end of the frame, which is taller than a short file) and at its sides. Boards are left alone.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function clampLeaf(view){const top=focusEntry();if(!top.leaf)return view;const v=viewSize(),head=topRoom(),hold=(at,size,from,to)=>Math.max(Math.min(from,to-size),Math.min(Math.max(from,to-size),at));
    view.x=hold(view.x,top.w*view.scale,12,v.w-12);view.y=hold(view.y,Math.min(top.codeH||top.h,top.h)*view.scale,head,v.h-16);return view}
  /**
   * Input: level (number | undefined: 1 for a card of this level, else the innermost box drawn)
   * Output: {id, it, whole (boolean)} | null
   * Processing: The box drawn now that is, or holds, the block a scroll was aimed at (whole: the block itself).
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function aimedItem(level){const all=boardBlocks();for(let b=all[nest.aim.id],n=0;b&&n<40;b=all[drawnParent(b)],n++){const it=nest.items.get(b.id);if(it&&(!level||it.level===level))return {id:b.id,it,whole:b.id===nest.aim.id}}return null}
  /**
   * Input: px (number), py (number), zoomingIn (boolean)
   * Output: void
   * Processing: Remember what a scroll that zooms in is aimed at: the innermost box under the pointer and the spot on it.
   *   It holds until the scroll pauses, turns around or the pointer moves, since each level entered lays its boxes out anew.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function takeAim(px,py,zoomingIn){const now=performance.now(),old=nest.aim;if(!zoomingIn){nest.aim=null;return}if(old&&now-old.at<AIM_MS&&Math.hypot(px-old.px,py-old.py)<=AIM_PX){old.at=now;return}
    const wx=(px-state.x)/state.scale,wy=(py-state.y)/state.scale;let hit=null;for(const [id,it] of nest.items){const r=it.rect;if(wx>=r.x&&wx<=r.x+r.w&&wy>=r.y&&wy<=r.y+r.h&&(!hit||r.w*r.h<hit.r.w*hit.r.h))hit={id,r}}
    nest.aim=hit&&{id:hit.id,fx:(wx-hit.r.x)/hit.r.w,fy:(wy-hit.r.y)/hit.r.h,px,py,at:now}}
  const AIM_MS=400,AIM_PX=6;
  /**
   * Input: next (number), cx (number | undefined), cy (number | undefined), smooth (boolean)
   * Output: void
   * Processing: Zoom around a screen point, eased over a few frames, entering or leaving blocks on the way. Zooming out never makes the board bigger, and zooming in never makes it smaller. A scroll keeps the block it was aimed at under the pointer (takeAim). The zoom chosen is kept when the canvas changes size (state.fitted).
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function zoomAt(next,cx,cy,smooth=!reducedMotion()){state.fitted=false;if(nest.blend&&!nest.blend.follow)endBlend();const v=viewSize(),px=cx??v.w/2,py=cy??v.h/2,base=nest.target||{x:state.x,y:state.y,scale:state.scale},want=next/state.scale*base.scale,held=clampScale(want),s=want<base.scale?Math.min(held,base.scale):Math.max(held,base.scale),aim=cx!=null&&nest.aim?aimedItem():null,r=aim?.it.rect;if(cx==null)nest.aim=null;
    const wx=aim?.whole?r.x+nest.aim.fx*r.w:(px-base.x)/base.scale,wy=aim?.whole?r.y+nest.aim.fy*r.h:(py-base.y)/base.scale;
    nest.target=clampLeaf({x:px-wx*s,y:py-wy*s,scale:s});nest.anchor=[px,py];nest.pendingEnter=null;if(!smooth){Object.assign(state,nest.target);nest.target=null;applyCamera();checkDepth(Math.sign(s-base.scale));return}if(!nest.anim)nest.anim=requestAnimationFrame(stepCamera)}
  /**
   * Input: none
   * Output: void
   * Processing: One animation frame of the camera easing toward its target. Position moves in step with the scale, so
   *   what is under the pointer stays under it the whole way and the card entered is the one pointed at. A scroll's aim
   *   (takeAim) holds while the camera moves, however long a new level takes to draw.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function stepCamera(){nest.anim=0;const t=nest.target;if(!t)return;const before=state.scale,k=.28;state.scale=before*Math.pow(t.scale/before,k);const span=t.scale-before,move=Math.abs(span)<before*1e-4?k:(state.scale-before)/span;state.x+=(t.x-state.x)*move;state.y+=(t.y-state.y)*move;
    const done=Math.abs(Math.log(t.scale/state.scale))<.002&&Math.abs(t.x-state.x)<.5&&Math.abs(t.y-state.y)<.5;if(done){Object.assign(state,t);nest.target=null;if(state.fitted)window.PlovaneLod?.apply(state.scale,true);const id=nest.pendingEnter;nest.pendingEnter=null;const it=id&&nest.items.get(id);if(it&&it.level===1){enter(id,it.rect);return}}applyCamera();checkDepth(Math.sign(state.scale-before));if(nest.aim)nest.aim.at=performance.now();if(nest.target&&!nest.anim)nest.anim=requestAnimationFrame(stepCamera)}
  /**
   * Input: animate (boolean)
   * Output: void
   * Processing: Fit the focus in the canvas's free area (freeRoom: clear of the bars, palette, tray and dock; code
   *   frames show from the top).
   * Changed by: Claude
   * Date: 2026-12-22
   */
  /**
   * Input: none
   * Output: number
   * Processing: Pixels at the top of the board covered by the toolbar, overlay bar and editor tabs.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function headRoom(){return Math.max(104,(parseFloat($('#canvas-viewport').style.getPropertyValue('--focus-top'))||0)+3)}
  /**
   * Input: none
   * Output: number
   * Processing: Pixels at the top of the board the Atlas invitation takes when it has a line of its own (view-setup.js dock); 0 when it is in the overlay bar or away.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function inviteRoom(){const card=$('.vs-invite:not(.vs-docked)');return card&&isShown(card)?Math.ceil(card.getBoundingClientRect().bottom-$('#canvas-viewport').getBoundingClientRect().top+10):0}
  for(const kind of ['plovane:bars','plovane:invite'])document.addEventListener(kind,()=>{if(state.data&&state.fitted&&headRoom()+inviteRoom()!==fit.head)fit()});
  function fit(animate=false){if(!state.data)return;state.fitted=true;nest.anchor=null;fit.head=headRoom()+inviteRoom();if(reducedMotion())animate=false;const goal=fitGoal();
    if(animate){nest.target=goal;if(!nest.anim)nest.anim=requestAnimationFrame(stepCamera)}else{nest.target=null;Object.assign(state,goal);applyCamera(true)}}
  /**
   * Input: none
   * Output: {x, y, scale}
   * Processing: The camera that fits the focus in the free area (fit). A file's code is never fitted smaller than can be read (under 11px lod.js hides it): in a narrow window it starts at its top left corner and scrolls sideways.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function fitGoal(){const top=focusEntry(),v=viewSize(),R=freeRoom(),room={w:Math.max(120,v.w-R.l-R.r),h:Math.max(120,v.h-R.t-R.b)},visibleH=top.leaf?Math.min(top.h,top.w*room.h/room.w):top.h,s=Math.max(Math.min(room.w/top.w,room.h/visibleH),top.leaf&&top.codeFont?12.5/top.codeFont:0);return {scale:s,x:R.l+Math.max(0,room.w-top.w*s)/2,y:R.t+(top.leaf?0:(room.h-top.h*s)/2)}}
  /**
   * Input: none
   * Output: number
   * Processing: Pixels at the top of the canvas kept clear for the toolbars and the focus bar, so a zoomed-in level's
   *   title is never drawn under them (the overlay bar pushes the focus bar down by 46 px): at least 104 (150 under the
   *   overlay bar), more when the focus bar as drawn reaches lower (a long name, extra buttons), 6 px under its bottom.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  /**
   * Input: none
   * Output: {w, h} (pixels)
   * Processing: The free part of the canvas a fitted level is drawn in (the viewport less freeRoom's margins).
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function roomOf(){const v=viewSize(),R=freeRoom();return {w:Math.max(120,v.w-R.l-R.r),h:Math.max(120,v.h-R.t-R.b)}}
  /**
   * Input: none
   * Output: {l, t, r, b} (pixels)
   * Processing: The margins of the canvas that floating controls cover, so a fitted level is drawn in the free area
   *   only: the bars at the top (topRoom), the tool palette on the left (a row at the bottom in a short window), the block tray, hint line, minimap, Tasks chip and zoom
   *   buttons at the bottom, and the chat dock where it overlaps the canvas (not while it shrinks to one line as you work); the sides also keep room for arrow lanes and labels
   *   drawn just outside the cards.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function freeRoom(){const vp=$('#canvas-viewport'),relax=document.body.classList.contains('relax'),out={l:28,t:relax?28:topRoom(),r:28,b:16};if(!vp||relax)return out;const V=vp.getBoundingClientRect(),shown=e=>e&&e.offsetParent&&e.getBoundingClientRect().width>0;
    const pal=$('.studio-palette');if(shown(pal)){const r=pal.getBoundingClientRect();if(r.height>r.width)out.l=Math.max(out.l,r.right-V.left+16);else out.b=Math.max(out.b,V.bottom-r.top+10)}  // a short window has it as a row at the bottom; an open panel moves it to the left there
    const slimDock=document.body.classList.contains('dock-auto');  // the prompt panel opens over the board only while you type (agent-chat.js): fit for the board as you work on it
    for(const sel of ['#block-tray .tray-toggle','.canvas-hint','.zoom-controls','#minimap','#task-chip',...(slimDock?[]:['.prompt-dock'])]){const e=$(sel);if(!shown(e))continue;const r=e.getBoundingClientRect();if(r.top<V.bottom&&r.bottom>V.top+V.height*.6)out.b=Math.max(out.b,V.bottom-r.top+10)}
    return out}
  function topRoom(){const vp=$('#canvas-viewport'),base=Math.max(headRoom(),inviteRoom(),vp?.classList.contains('ex-has-bar')?150:104),bar=$('#focus-bar');if(!vp||!bar||!bar.offsetParent)return base;const b=bar.getBoundingClientRect();return b.height?Math.max(base,Math.ceil(b.bottom-vp.getBoundingClientRect().top+6)):base}
  /**
   * Input: id (string)
   * Output: boolean
   * Processing: A function or method card from functions-view.js opens the code reader at its first line; true when it did.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function openFunction(id){const b=boardBlocks()[id],at=window.PlovaneFunctions?.codeTarget?.(b);if(!at||childrenOf(id).length||!window.PlovaneCodeView?.open)return false;state.selected=id;window.PlovaneCodeView.open(at.path,'code',{line:at.line});return true}
  /**
   * Input: id (string)
   * Output: void
   * Processing: Zoom into a card in view as one continuous zoom (blendIn: the card grows into its level, ~420 ms); a
   *   function card (functions-view.js) opens the code reader at its first line instead, and a file starts fetching its
   *   functions on the way in. With less motion asked for, the level just changes.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function flyInto(id){nest.anchor=null;if(window.PlovaneNested?.open?.(boardBlocks()[id]))return;if(openFunction(id))return;window.PlovaneFunctions?.pending?.(boardBlocks()[id]);const it=nest.items.get(id);if(it&&it.level===1&&enterable(id)&&blendOK()&&blendIn(id,it))return;if(reducedMotion()&&it&&it.level===1&&enterable(id)){enter(id,it.rect);fit();return}if(!it||!enterable(id)){openBlock(id);return}if(it.level!==1){flyTo(id);return}const v=viewSize(),r=it.rect,R=freeRoom(),rw=Math.max(120,v.w-R.l-R.r),rh=Math.max(120,v.h-R.t-R.b),s=clampScale(Math.min(rw/r.w,rh/r.h));nest.target={scale:s,x:R.l+rw/2-(r.x+r.w/2)*s,y:R.t+rh/2-(r.y+r.h/2)*s};nest.pendingEnter=id;if(!nest.anim)nest.anim=requestAnimationFrame(stepCamera)}
  /**
   * Input: id (string)
   * Output: void
   * Processing: Jump straight to any block: rebuild the zoom path from the project down to it and fit it (a folder
   *   folded into a run of folders goes to the folder standing for the run). In a sub-whiteboard the path starts at its
   *   folder; a block outside it is shown on the nearest whiteboard around that holds it. The action popup of the block
   *   clicked before is closed, since it would float over the new view, and that block is no longer the selected one.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function flyTo(id){const all=boardBlocks();if(!all[id])id=chainCache.absorbed.get(id)||id;if(!all[id])return;hidePopup();const pathTo=()=>{const path=[];let b=all[id],guard=0;while(b&&guard++<40){path.unshift(b.id);b=all[drawnParent(b)]}return path};
    let chain=pathTo(),board=currentBoard();while(rootOf(board)&&!chain.includes(rootOf(board)))board=liveBoard(board.parent);
    if(board!==currentBoard()){switchBoard(board.id,{animate:false});toast(`Back to ${boardName(board)}.`);chain=pathTo()}  // leaving a sub-whiteboard groups the levels anew
    nest.stack=nest.stack.slice(0,1);const root=focusEntry().id;for(const next of chain.slice(chain.indexOf(root)+1)){const top=nest.stack[nest.stack.length-1],kids=childrenOf(top.id),i=kids.findIndex(k=>k.id===next);if(i<0||!enterable(next))break;const r=cellsOf(kids,innerOf({x:0,y:0,w:top.w,h:top.h}))[i];nest.stack.push({id:next,w:FRAME_W,h:r.h*FRAME_W/r.w})}
    state.selected=nest.stack[nest.stack.length-1].id===id?null:id;render();fit();fadeIn()}
  /**
   * Input: none
   * Output: void
   * Processing: The overview map: the focus frame, its cards (each tagged with its block id, data-mini: two cards
   *   may share a name) and the part of it on screen.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function renderMinimap(){const mini=$('.mini-inner');if(!mini)return;const top=focusEntry(),rect=mini.getBoundingClientRect(),k=Math.min((rect.width-8)/top.w,(rect.height-8)/top.h)||0;nest.mini={k,ox:(rect.width-top.w*k)/2,oy:(rect.height-top.h*k)/2,w:rect.width,h:rect.height};const label=$('#minimap .mini-label'),here=top.id?boardBlocks()[top.id]?.name:rootTitle();if(label)label.textContent=here?`OVERVIEW · ${here}`:'OVERVIEW';
    mini.innerHTML=[...nest.items].filter(([,it])=>it.level===1).map(([id,it])=>{const b=boardBlocks()[id]||{};return `<i class="mini-rect ${esc(b.kind||'')}" data-mini="${esc(id)}" title="${esc(b.name||id)}" style="left:${nest.mini.ox+it.rect.x*k}px;top:${nest.mini.oy+it.rect.y*k}px;width:${Math.max(2,it.rect.w*k)}px;height:${Math.max(2,it.rect.h*k)}px"></i>`}).join('')+'<i class="mini-view"></i>';updateMiniView()}
  /**
   * Input: none
   * Output: void
   * Processing: Move the minimap's window to match the camera.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function updateMiniView(){const view=$('.mini-inner .mini-view'),m=nest.mini;if(!view||!m)return;const v=viewSize(),x0=m.ox+(-state.x/state.scale)*m.k,y0=m.oy+(-state.y/state.scale)*m.k,x1=x0+v.w/state.scale*m.k,y1=y0+v.h/state.scale*m.k,cl=(a,lo,hi)=>Math.max(lo,Math.min(hi,a));
    // Kept inside the map (a window bigger than the level would cover the label); the whole level in view shows no window.
    const l=cl(x0,0,m.w),t=cl(y0,0,m.h),r=cl(x1,0,m.w),b=cl(y1,0,m.h),all=x0<=m.ox+1&&y0<=m.oy+1&&x1>=m.w-m.ox-1&&y1>=m.h-m.oy-1;view.style.cssText=`left:${l}px;top:${t}px;width:${Math.max(4,r-l)}px;height:${Math.max(4,b-t)}px${all?';opacity:0':''}`}
  /**
   * Input: none
   * Output: object | null
   * Processing: The block the focus bar's actions apply to: the selected card, else the focus.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function actionBlock(){const all=boardBlocks(),top=nest.stack[nest.stack.length-1];return (state.selected&&all[state.selected])||(top?.id?all[top.id]:null)}
  /**
   * Input: b (object)
   * Output: Promise<void>
   * Processing: Ask the chosen AI to outline a block's file (or folder) as nested blocks, once per file however often it is clicked; explain the options when there is no key.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function generateBlocks(b){if(!b){toast('Zoom into a file or folder first.',true);return}const path=b.kind==='folder'?(b.path||''):(b.meta?.file||b.path);if(path==null){toast('This block has no code behind it.',true);return}const provider=$('#provider-select')?.value||'anthropic',codeOf=x=>x?(x.kind==='folder'?(x.path||''):(x.meta?.file||x.path)):null;
    return once(`blocks ${path}`,async()=>{toast(`${providerLabel(provider)} is reading ${path||'the project'}…`);try{const data=await request('command',{method:'POST',body:JSON.stringify({command:`/blocks generate ${quoteArg(path||'.')} --provider ${provider}`})});const r=data.result||{};window.PlovaneLive?.showBlocks?.(path);await refresh();toast(`${r.blocks||0} blocks made by ${providerLabel(provider)}${r.failed?.length?`; ${r.failed.length} files failed`:''}.`);const owner=b.kind==='folder'?b.id:(boardBlocks()[r.files?.[0]?.block]?r.files[0].block:b.id);flyTo(owner)}
    catch(e){if(/API key/i.test(e.message))openModal('Connect an AI to make blocks',`<p>${esc(e.message)}</p><div class="modal-actions"><button class="secondary" data-action="split-functions">ƒ One block per function (no AI)</button><button data-action="connections">Add an API key…</button></div>`,'AI BLOCKS');else toast(e.message,true)}},()=>codeOf(actionBlock())===path?$$('[data-action="generate-blocks"]'):[])}
  /**
   * Input: b (object)
   * Output: Promise<void>
   * Processing: Blocks for a file without AI: its functions, with their statements inside.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function splitFunctions(b){const path=b&&(b.meta?.file||b.path);if(!path){toast('Zoom into a file first.',true);return}return once('detail',async()=>{try{if(!await rebuildSteps(path,2))return;window.PlovaneLive?.showBlocks?.(path);$('#modal').open&&$('#modal').close();await refresh();const owner=Object.values(boardBlocks()).find(x=>x.kind==='file'&&x.path===path);if(owner)flyTo(owner.id)}catch(e){toast(e.message,true)}},()=>$$('[data-action="split-functions"],[data-live="degree"]'))}
  /**
   * Input: path (string), detail (number)
   * Output: Promise<object | null>
   * Processing: Redraw a file's blocks at a level of detail. Step edits not compiled into the code yet would be lost, so ask before discarding them; null when the person keeps them. Says so when the file gave no blocks.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function rebuildSteps(path,detail){const view=extra=>request('command',{method:'POST',body:JSON.stringify({command:`/blocks view ${quoteArg(path)} --detail ${detail}${extra}`})}).then(data=>{if(!data.result?.steps?.length)toast(resultSentence('/blocks view',data.result));return data});
    try{return await view('')}catch(e){if(e.code!=='CONFLICT'||!/--discard/.test(e.message))throw e}
    const go=await askConfirm('Discard your step edits?',`Some steps of ${path} have edits that are not in the code yet. Showing it at another level of detail rebuilds the steps from the code and drops those edits. To keep them, cancel and compile them first with /compile.`,{ok:'Discard edits',cancel:'Keep edits'});return go?view(' --discard'):null}
  /**
   * Input: b (object)
   * Output: Promise<void>
   * Processing: Open a block's file in the code editor, scrolled to the block's lines with the caret at the first (nothing selected, so typing never replaces them); a whole file opens at line 1. Each opening has its own record (ed.file), so a save knows whether its file is still the one shown.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function editCode(b){const src=codeSource(b),path=src?.path||(b?.kind==='file'?b.path:null);if(!path){toast('This block has no file to edit.',true);return}if(saving.has(path)){toast(`${path} is still being saved. It opens when that is done.`);let left=false;const leave=()=>{left=true},kinds=['pointerdown','keydown'];kinds.forEach(k=>addEventListener(k,leave,true));await saving.get(path);kinds.forEach(k=>removeEventListener(k,leave,true));if(left)return}  // closed while its save still runs: what is on disk now is about to be the old text. Whoever did something else meanwhile is not called back
    try{const data=await request('command',{method:'POST',body:JSON.stringify({command:`/open ${quoteArg(path)}`})}),text=data.result?.content,ed=$('#code-editor'),area=$('#code-editor textarea');if(typeof text!=='string')throw new Error(`${path} could not be read as a file.`);kept=!ed.hidden&&ed.dataset.path===path&&area.value!==ed.base;if(kept){area.focus({preventScroll:true});return}  // asked twice: what was typed since stays
      ed.file={};ed.dataset.path=path;ed.dataset.block=blockAtPath(path);editorText(text);$('#code-editor .editor-path').textContent=path;ed.hidden=false;area.setSelectionRange(0,0);area.scrollTop=area.scrollLeft=0;syncGutter();area.focus({preventScroll:true});
      if(src&&src.to!==Infinity){const lines=text.split('\n'),start=lines.slice(0,src.from-1).join('\n').length+(src.from>1?1:0);area.setSelectionRange(start,start);area.scrollTop=(src.from-3)*parseFloat(getComputedStyle(area).lineHeight)}}catch(e){toast(e.message,true)}}
  /**
   * Input: none
   * Output: void
   * Processing: Line numbers beside the editor, scrolled with it.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function syncGutter(){const area=$('#code-editor textarea'),gutter=$('#code-editor .editor-gutter'),n=area.value.split('\n').length;if(gutter.childElementCount!==n)gutter.textContent=Array.from({length:n},(_,i)=>i+1).join('\n');gutter.scrollTop=area.scrollTop;$('#code-editor').classList.toggle('dirty',area.value!==$('#code-editor').base)}
  /**
   * Input: text (string: a file's text)
   * Output: void
   * Processing: Put a file's text as it is on disk in the zoomed-in editor. Text that would not be written back as the same bytes (an image, another encoding) can only be read, and a line above says why.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function editorText(text){const area=$('#code-editor textarea'),plain=PlovaneEditing.isText(text);area.value=text;area.readOnly=!plain;$('#code-editor').base=area.value;editorNotice(plain?'':PlovaneEditing.NOT_TEXT)}
  const saving=new Map();  // the files being saved from the zoomed-in editor, each with the end of its save
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Save the editor's text to the file (refused if the file changed meanwhile, and never for one that can only be read); undo restores it. Asked again while a save runs, it saves the text there was then after it. The result shows only on the file it is for: another may be open by now.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function saveCode(){const ed=$('#code-editor'),area=$('#code-editor textarea'),file=ed.file;if(area.readOnly)return;file.next=area.value;if(file.saving)return;file.saving=true;const first=ed.dataset.path;let done;const end=new Promise(ended=>{done=ended});saving.set(first,end);let path=ed.dataset.path,base=ed.base,saved=false;
    try{while(file.next!=null&&!(saved&&file.next===base)){const content=file.next;file.next=null;if(ed.file===file)path=ed.dataset.path;  // renamed meanwhile
      const data=await request('op',{method:'POST',body:JSON.stringify({op:'file.save',args:{path,content,base}})});base=content;saved=true;delete nest.code[path];if(ed.file===file){ed.base=content;editorNotice('');syncGutter()}
      toast(data.result?.changed===false?'No changes to save.':`Saved ${path}. ⌘Z on the board undoes it.`);(data.notes||[]).forEach(n=>toast(n))}}catch(e){toast(e.message,true)}
    file.next=null;file.saving=false;if(saving.get(first)===end)saving.delete(first);done();if(saved)await refresh()}
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Close the editor, asking first when there are unsaved edits.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function closeEditor(){const ed=$('#code-editor');if($('#code-editor textarea').value!==ed.base&&!await askConfirm('Discard your unsaved edits?',`${ed.dataset.path} has changes that are not saved.`,{ok:'Discard edits',cancel:'Keep editing'}))return;ed.hidden=true}
  // Leaving the page asks first while the zoomed-in editor has unsaved text (workbench.js and code-view.js ask for theirs).
  window.addEventListener('beforeunload',e=>{const ed=$('#code-editor');if(!ed.hidden&&$('#code-editor textarea').value!==ed.base){e.preventDefault();e.returnValue=''}});
  // Another program's edit to a file raises no event when nothing on the board changes, so an open editor looks for itself: when the window is used again, and every few seconds.
  const lookAgain=()=>{if(!document.hidden&&state.online&&!$('#code-editor').hidden)once('look at the open file',syncEditor)};
  window.addEventListener('focus',lookAgain);setInterval(lookAgain,4000);
  /**
   * Input: path (string)
   * Output: string
   * Processing: The id of the block for a file on the open board, or nothing. A rename or move keeps a block's id, so an editor can follow its file.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function blockAtPath(path){return Object.values(rawBlocks()).find(b=>b.kind==='file'&&b.path===path)?.id||''}
  /**
   * Input: text (string), reload (boolean)
   * Output: void
   * Processing: Say something in a line at the top of the zoomed-in editor, with a button to read the file again; no text removes it.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function editorNotice(text,reload=false){let line=$('#code-editor .editor-notice');if(!text){line?.remove();return}if(!line){line=document.createElement('div');line.className='editor-notice';line.setAttribute('role','status');$('#code-editor header').after(line)}line.innerHTML=`<span>${esc(text)}</span>${reload?'<button type="button" class="secondary" data-action="editor-reload">Load the new version</button>':''}`}
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Keep the zoomed-in editor in step with its file after any change (undo, a rename, another program): follow a renamed file, show the new text when there are no unsaved edits, else keep them and say what happened. While a save runs, the file on disk says nothing about other programs, so it is looked at after it.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function syncEditor(){const ed=$('#code-editor'),area=$('#code-editor textarea');if(ed.hidden)return;const moved=rawBlocks()[ed.dataset.block]?.path;
    if(moved&&moved!==ed.dataset.path){ed.dataset.path=moved;$('#code-editor .editor-path').textContent=moved}
    const path=ed.dataset.path,file=ed.file,base=ed.base;if(file.saving)return;let text;try{text=(await request('command',{method:'POST',quiet:true,body:JSON.stringify({command:`/open ${quoteArg(path)}`})})).result?.content}catch(e){if(e.code==='NOT_FOUND'&&!ed.hidden&&ed.dataset.path===path){if(area.value===ed.base){ed.hidden=true;toast(`${path} no longer exists, so its editor was closed.`)}else editorNotice(`${path} no longer exists. Your unsaved text is kept here; copy it before closing.`)}return}
    if(text===undefined||ed.hidden||ed.dataset.path!==path||ed.file!==file||file.saving||ed.base!==base)return;if(text===ed.base){editorNotice(area.readOnly?PlovaneEditing.NOT_TEXT:'');return}
    if(area.value!==ed.base){editorNotice('This file changed on disk. Your unsaved edits are kept, but saving them would overwrite the change, so it is refused.',true);return}
    const at=area.selectionStart,top=area.scrollTop;editorText(text);area.setSelectionRange(Math.min(at,text.length),Math.min(at,text.length));area.scrollTop=top;syncGutter()}
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Replace the editor's text with the file on disk, asking first since the unsaved edits go.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function reloadEditor(){const ed=$('#code-editor');if(!await askConfirm('Load the new version?',`Your unsaved edits to ${ed.dataset.path} will be lost.`,{ok:'Load it',cancel:'Keep editing'}))return;ed.file={};$('#code-editor textarea').value=ed.base;await syncEditor()}
  /**
   * Input: none
   * Output: void
   * Processing: Draw the open tab of the side bar. What had the focus in it has it again afterwards (found by its data attributes, and its class when two buttons do the same), and the file list stays where it was scrolled.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function renderSidebar(){
    const board=state.data.board||state.data,blocks=Object.values(board.blocks||{}),host=$('#sidebar-content');
    const keyOf=node=>JSON.stringify({...node.dataset}),held=host.contains(document.activeElement)&&document.activeElement!==host?keyOf(document.activeElement):'',kind=document.activeElement?.className,scrolled=$('.wb-tree',host)?.scrollTop||0;
    if(state.tab==='files'&&window.PlovaneWorkbench){host.innerHTML=window.PlovaneWorkbench.explorerHTML()}else if(state.tab==='files'){
      const folders=blocks.filter(b=>b.kind==='folder'),files=blocks.filter(b=>b.kind==='file');
      host.innerHTML=`<div class="side-section-title">PROJECT FILES <button data-action="new-file">＋</button></div><div class="tree-row selected"><span class="tree-icon">⌄</span><span class="tree-icon">▰</span>${esc(projectName())}</div>${folders.map(f=>`<div class="tree-row tree-indent" data-open="${esc(f.id)}"><span class="tree-icon">⌄</span><span class="tree-icon">▰</span>${esc(f.name)}</div>${files.filter(x=>inFolder(x,f)).map(x=>`<div class="tree-row tree-indent" data-open="${esc(x.id)}"><span class="tree-icon file">▧</span>${esc(x.name)}<span class="tree-count">${x.status==='generated'?'●':''}</span></div>`).join('')}`).join('')}${files.filter(x=>!folders.some(f=>inFolder(x,f))).map(x=>`<div class="tree-row tree-indent" data-open="${esc(x.id)}"><span class="tree-icon file">▧</span>${esc(x.name)}</div>`).join('')}${folders.length||files.length?'':'<div class="empty-state">No files on the board yet. Use File › Import project, or ＋ to create one.</div>'}`;
    }else if(state.tab==='agents'){
      host.innerHTML=agentsPanel(board);
    }else if(state.tab==='activity'){
      host.innerHTML=activityPanel();
    }else if(state.tab==='services'){
      const svcs=blocks.filter(b=>['service','server','database','external'].includes(b.kind));
      host.innerHTML=`<div class="side-section-title">SERVICES <button data-action="service-new" title="Add a service">＋</button></div>${svcs.map(s=>`<div class="service-card"><b>${iconOf(s)} &nbsp;${esc(s.name)}</b><small>${esc(s.meta?.language||s.kind)} · ${Object.values(board.endpoints||{}).filter(e=>e.service===s.id).length||'—'} endpoints</small></div>`).join('')||'<div class="empty-state">No services on this layer.</div>'}`;
    }else{
      const code=blocks.filter(b=>['file','function','code'].includes(b.kind));
      host.innerHTML=`<div class="side-section-title">CODE & PROVENANCE <button data-command="/history">◷</button></div>${code.map(b=>`<div class="code-card"><div class="tree-row" data-open="${esc(b.id)}"><span class="tree-icon file">${kinds[b.kind]}</span>${esc(b.name)}<span class="tree-count">${b.status==='generated'?'NEW':'✓'}</span></div><small style="display:block;padding:2px 7px;color:var(--muted);font-size:8px">${esc(b.path||(b.meta?.prompt?`Prompt: ${b.meta.prompt}`:b.meta?.library?'Verified library':b.kind))} · ${Number(b.meta?.tokens||0)} tokens</small></div>`).join('')||'<div class="empty-state">Select a file to inspect its source.</div>'}`;
    }
    const tree=$('.wb-tree',host);if(tree)tree.scrollTop=scrolled;
    if(held){const same=$$('button,[tabindex]',host).filter(node=>keyOf(node)===held);(same.find(node=>node.className===kind)||same[0])?.focus({preventScroll:true})}
    host.onclick=e=>{if(e.target.closest('[data-action],[data-command]'))return;const open=e.target.closest('[data-open]');if(open){closeDiagram();flyTo(open.dataset.open)}};
  }
  /**
   * Input: b (object: a group card)
   * Output: string
   * Processing: " · N inside" for a group card's zoom button: its own count, else the cards drawn inside it; empty when unknown.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function insideText(b){const n=b.meta?.count??childrenOf(b.id).length;return Number.isFinite(n)&&n>0?` · ${n} inside`:''}
  /**
   * Input: id (string)
   * Output: object[]
   * Processing: The arrows the board draws to or from this card: the same list drawArrows uses (calls inside files
   *   included), an end anywhere inside the card counting as the card, arrows wholly inside it left out.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function arrowsOfBlock(id){const all=boardBlocks(),within=x=>{let cur=all[x],guard=0;while(cur&&guard++<60){if(cur.id===id)return true;cur=all[drawnParent(cur)]}return false};
    return levelArrows().filter(a=>within(a.source??a.from??a.source_node_id)!==within(a.target??a.to??a.target_node_id))}
  /**
   * Input: node (HTMLElement), id (string)
   * Output: none (shows the selection popup)
   * Processing: The actions for a clicked block, above it (placeSelection); Code only for a block with a source file, so a folder never offers it. A group card only zooms in.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function showSelection(node,id=node.dataset.block){const p=$('#selection-popup'),b=boardBlocks()[id];if(!b)return;p.innerHTML=b.meta?.virtual?`<button data-action="zoom-into" data-block="${esc(id)}">⤢ Zoom in${insideText(b)}</button>`:`${enterable(id)?`<button data-action="zoom-into" data-block="${esc(id)}">⤢ Zoom in</button>`:''}<button data-action="info">ⓘ Details</button>${(b.path||b.meta?.file)?'<button data-action="generate-blocks">✦ AI blocks</button>':''}${codeSource(b)?.path?'<button data-action="edit-code">✎ Code</button>':''}<button data-action="edit">Rename</button><button data-action="connect">↗ Connect</button>`;p.dataset.card=node.dataset.block;p.dataset.at='';p.classList.add('show');placeSelection()}
  /**
   * Input: none
   * Output: void
   * Processing: Keep the actions of a clicked block above its card as the board is redrawn or zoomed. They close when the card is no longer on this level (then nothing is selected either) or is out of view.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function placeSelection(){const p=$('#selection-popup');if(!p.classList.contains('show'))return;const node=$(`#blocks .nest-card[data-block="${CSS.escape(p.dataset.card)}"]`);if(!node){state.selected=null;hidePopup();return}
    const r=node.getBoundingClientRect(),v=$('#canvas-viewport').getBoundingClientRect();if(r.right<v.left||r.left>v.right||r.bottom<v.top||r.top>v.bottom){hidePopup();return}
    const side=$('.op-panel'),limit=side?side.offsetLeft:v.width,left=Math.max(8,Math.min(limit-p.offsetWidth-8,r.left-v.left)),top=Math.max(52,r.top-v.top-40),at=`${Math.round(left)},${Math.round(top)}`;if(at===p.dataset.at)return;
    p.dataset.at=at;p.style.left=`${left}px`;p.style.top=`${top}px`;document.dispatchEvent(new CustomEvent('plovane:bars'))}  // with no room beside the detail panel, the panel starts below it (open-view.js place)
  /**
   * Input: command (string), result (object)
   * Output: string | null
   * Processing: A readable view of a read-only command's result: /rank and /discover as code cards (fit, licence, from GitHub, Insert), /outline as a list of definitions, /symbol as its code; null for anything else (shown as JSON).
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function resultView(command,result){
    const verb=command.trim().split(/\s+/)[0];
    if((verb==='/rank'||verb==='/discover')&&Array.isArray(result?.recommendations)){
      const gh=result.github;
      const head=gh?`<div class="rv-github">Nothing in the library fit, so Plovane searched GitHub${gh.added?.length?` and added ${gh.added.length} licence-checked file${gh.added.length>1?'s':''} to the library`:''}.${(gh.install_instead||[]).filter(Boolean).length?` A package already does this: <code>${esc(gh.install_instead.filter(Boolean)[0])}</code>`:''}</div>`:'';
      const cards=result.recommendations.map(c=>{const fit=c.fit||'';const fromGh=c.new||c.from==='github';return `<article class="rv-card">
        <div class="rv-top"><b>${esc(c.name||c.block_id)}</b><code>${esc((c.signature||'()').replace(/\s+/g,' ').slice(0,80))}</code>${fit?`<span class="rv-fit rv-${esc(fit)}">${esc(fit)} fit</span>`:''}${fromGh?'<span class="rv-gh">from GitHub</span>':''}</div>
        <p>${esc((c.comments||c.description||'').split('\n')[0].slice(0,180))}</p>
        <div class="rv-foot"><span>${esc(c.license||'')}</span>${c.source_url?`<a href="${esc(c.source_url)}" target="_blank" rel="noopener">source</a>`:''}<button data-action="use-entry" data-entry="${esc(c.block_id)}">Insert…</button></div></article>`}).join('');
      const adv=result.advice;
      const advice=adv?`<div class="rv-advice rv-do-${esc(adv.do)}"><b>${esc({use:'Use it',check:'Check it first',write:'Write it yourself'}[adv.do]||adv.do)}</b> — ${esc(adv.why||'')}</div>`:'';
      return `${advice}${head}<div class="rv-cards">${cards||'<p class="muted">Nothing found. Write it yourself, or try other words.</p>'}</div>`;
    }
    if(verb==='/outline'&&typeof result?.outline==='string'){
      const rows=result.outline.split('\n').filter(l=>l.trim()).map(line=>{
        const m=line.match(/^(\s*)(\d+-\d+)\s+(.*?)(?:\s+#\s+(.*))?$/);
        if(!m)return `<div class="rv-file">${esc(line.trim().replace(/\(1 lines\)$/,'(1 line)'))}</div>`;
        return `<div class="rv-def${m[1].length?' rv-member':''}"><span>${esc(m[2].replace('-','–'))}</span><code>${esc(m[3])}</code>${m[4]?`<small>${esc(m[4])}</small>`:''}</div>`});
      return `<div class="rv-outline">${rows.join('')}</div>`;
    }
    if(verb==='/outline'&&result){
      const items=result.files?result.files:[result];
      const rows=items.flatMap(f=>[`<div class="rv-file">${esc(String(f.file||f.path||'').replace(/\(1 lines\)$/,'(1 line)'))}</div>`,...(f.items||[]).flatMap(i=>[i,...(i.members||[]).map(m=>({...m,member:true}))]).map(i=>`<div class="rv-def${i.member?' rv-member':''}"><span>${esc((i.lines||[]).join('–'))}</span><code>${esc(i.sig)}</code>${i.doc?`<small>${esc(i.doc)}</small>`:''}</div>`)]);
      return rows.length>1?`<div class="rv-outline">${rows.join('')}</div>`:null;
    }
    if(verb==='/symbol'&&result?.code)return `<div class="rv-file">${esc(result.file||'')} · lines ${esc((result.lines||[result.start,result.end]).join('–'))}</div><pre>${esc(result.code)}</pre>`;
    return null;
  }
  /**
   * Input: title (string), html (string)
   * Output: void
   * Processing: Show ranked code quietly in a corner card that asks nothing and closes itself after a while (not while hovered).
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function quietCard(title,html){
    let card=document.getElementById('rv-quiet');
    if(!card){card=document.createElement('aside');card.id='rv-quiet';card.className='rv-quiet';card.setAttribute('aria-live','polite');document.body.append(card)
      card.addEventListener('mouseenter',()=>clearTimeout(card.timer));card.addEventListener('mouseleave',()=>{card.timer=setTimeout(()=>card.hidden=true,6000)})
      card.addEventListener('click',e=>{if(e.target.closest('[data-rv-close]'))card.hidden=true})}
    card.innerHTML=`<header><b>${esc(title.replace(/\s--.*$/,''))}</b><button data-rv-close aria-label="Close">×</button></header>${html}`;
    card.hidden=false;clearTimeout(card.timer);card.timer=setTimeout(()=>card.hidden=true,15000);
  }
  function openModal(title,body,eyebrow='PLOVANE'){closeMenus(); $('#modal-title').textContent=title;$('#modal-eyebrow').textContent=eyebrow;$('#modal-body').innerHTML=body;if(!$('#modal').open)$('#modal').showModal();if($('#toast').classList.contains('show'))raiseToast() }
  function openBlock(id){const board=state.data.board||state.data,b=board.blocks?.[id];if(!b)return;state.selected=id;const p=position(b),arrows=arrowsOfBlock(id),nameOf=x=>boardBlocks()[x]?.name||x,shown=arrows.slice(0,40);let body=`<div class="row"><b>${esc(b.kind)}</b> · ${esc(b.status||'verified')}<br><span class="muted">${esc(b.path||b.id)} · Layer ${b.layer}</span></div><div class="row">Position ${Math.round(p.x)}, ${Math.round(p.y)} · ${p.w||b.w} × ${p.h||b.h}</div>`;if(b.kind==='code'||b.kind==='function')body+=`<div class="row">Source · ${esc(b.path||b.meta?.file||b.name)}</div><button data-action="open-code" data-block="${esc(id)}">Show code</button>`;if(b.kind==='file')body+=`<div class="row">Source · ${esc(b.path||b.name)}</div><button data-action="open-code" data-block="${esc(id)}">Open source</button>`;body+=`<div class="row"><b>Connections (${arrows.length})</b><br>${shown.map(a=>`${esc(a.type||'calls')} · ${esc(a.endpoint||`${nameOf(a.source??a.from)} → ${nameOf(a.target??a.to)}`)}${a.status?` · ${esc(a.status)}`:''}`).join('<br>')||'No connections'}${arrows.length>shown.length?`<br><span class="muted">+${arrows.length-shown.length} more</span>`:''}</div><div class="row">Provenance · ${b.status==='generated'?'Generated code awaiting approval':b.meta?.library?'Verified library code':b.meta?.source==='ai'?'Drawn by the whiteboard AI':b.path||b.meta?.file?'Your project\'s own code':'Drawn on the whiteboard'}<br><span class="muted">${esc(b.meta?.prompt||'Prompt provenance available in project history')} · ${Number(b.meta?.tokens||0)} tokens</span></div>`;openModal(b.name,body,'BLOCK DETAILS');render()}
  function record(prompt,data){const entry={prompt,at:new Date().toISOString(),tokens:Math.max(1,Math.ceil(prompt.trim().split(/\s+/).length*1.35)),result:data?.result?.message||data?.result?.id||'Command completed',kind:'prompt'};state.log.unshift(entry);state.log=state.log.slice(0,100);state.lastPrompt=prompt;localStorage.setItem('plovane-prompt-history',JSON.stringify(state.log));$('#token-count').textContent=`${state.log.reduce((n,x)=>n+x.tokens,0)} tokens`;$('#change-count').textContent=`${state.log.length} recent ${state.log.length===1?'change':'changes'}`;render()}
  /**
   * Input: result (object: what a command returned)
   * Output: string (HTML)
   * Processing: A result for people: project health, API checks, security scans, snapshots and Git status in sentences and rows, /template list, /overlay list and /overlay template list as one row each, overlays by the names the overlay bar uses (overlays.js nameOf) wherever a command answers with one, and anything else, a whole board too, as named fields (readable).
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function resultHTML(result){const r=result||{},verdict=(good,text)=>`<div class="result-verdict ${good?'good':'bad'}">${good?'✓':'⚠'} ${esc(text)}</div>`,count=(n,one,many)=>`${n} ${n===1?one:many}`,all=boardBlocks(),nameOf=id=>all[id]?.path||all[id]?.name||id,overlayName=id=>{const name=window.PlovaneOverlays?.nameOf(id)||id;return name===id?sentenceCase(id.replaceAll('_',' ')):name};
    if('healthy' in r){const list=r.problems||[],failing=r.failing_test_files||[];return verdict(r.healthy,r.healthy?'No problems found. Every block and arrow matches the code.':`${count(list.length,'problem','problems')} found.`)+list.map(p=>`<div class="row"><b>${esc(nameOf(p.block||p.arrow||''))}</b><br>${esc(p.problem)}</div>`).join('')+(r.tests_run?`<div class="row">${failing.length?`Failing tests: ${failing.map(esc).join(', ')}`:'The tests pass.'}</div>`:'<p class="muted">Tests were not run. <code>/health --run-tests</code> runs them too.</p>')}
    if('checked' in r&&Array.isArray(r.problems))return verdict(!r.problems.length,resultSentence('',r))+r.problems.map(p=>`<div class="row"><b>${esc(p.endpoint||nameOf(p.caller||p.arrow||''))}</b><br>${esc(p.problem)}</div>`).join('');
    if(Array.isArray(r.weak_spots)&&'scanned' in r){const more=(r.found||0)-r.weak_spots.length;return verdict(!r.found,resultSentence('',r))+r.weak_spots.map(w=>`<div class="row weak-spot ${esc(w.severity||'')}"><b>${esc(w.why||w.kind)}</b> <span class="severity">${esc(w.severity||'')}</span><br><span class="muted">${esc(w.file)}, line ${Number(w.line)||0}</span>${w.code?`<code class="weak-code">${esc(w.code)}</code>`:''}</div>`).join('')+(more>0?`<p class="muted">and ${more} more</p>`:'')}
    if(typeof r.explanation==='string'&&'source' in r)return `<div class="row"><b>${esc(r.target||'')}</b></div>${readable(r.explanation)}`;  // why the AI was not asked is in the notes above it
    if(r.saved&&r.path)return verdict(true,resultSentence('',r))+`<p class="muted">Kept in ${esc(r.path)}. <code>/snapshot ${esc(r.saved)} --restore</code> brings it back.</p>`;
    if('branch' in r&&Array.isArray(r.changed)){const sync=[r.ahead?`${count(r.ahead,'commit','commits')} to push`:'',r.behind?`${count(r.behind,'commit','commits')} to pull`:''].filter(Boolean).join(', ');return `<div class="row"><b>Branch ${esc(r.branch)}</b><br>${esc(sync||(r.ahead==null?'Not connected to a remote branch':'Up to date with the remote branch'))}</div><div class="row"><b>${r.changed.length?count(r.changed.length,'changed file','changed files'):'No uncommitted changes'}</b>${r.changed.map(c=>`<br><code>${esc(c.state||'')}</code> ${esc(c.path)}`).join('')}</div>`}
    if(Array.isArray(r.templates)&&r.templates.every(t=>t.template))return r.templates.length?`<div class="template-list">${r.templates.map(t=>`<button class="template-row" data-command="/overlay from ${esc(quoteArg(t.template))}" data-needs="${esc(Object.keys(t.params||{}).filter(k=>t.params[k]==='').join(' '))}"><b>${esc(overlayName(t.template))}</b>${t.description&&t.description!==overlayName(t.template)?`<span>${esc(t.description)}</span>`:''}<small>${esc(t.template)}${t.builtin?' · built in':''}${t.on_board?' · on this board':''}</small></button>`).join('')}</div><p class="muted">Pick one to add it to this whiteboard.</p>`:'<div class="empty-state">No overlay templates.</div>';
    if(Array.isArray(r.overlays)&&r.overlays.every(o=>o.overlay))return r.overlays.length?r.overlays.map(o=>`<div class="row"><b>${esc(overlayName(o.overlay))}</b> · ${esc(o.state==='on'?'on':o.state||'off')}<br><span class="muted">${esc(o.overlay)}${o.parent?` · in ${esc(overlayName(o.parent))}`:''}</span></div>`).join(''):'<div class="empty-state">No overlays on this whiteboard yet. <code>/overlay template list</code> shows the ones you can add.</div>';
    // One overlay added, shown, hidden or focused: its name, and the overlay it is part of. "added" also lists what was there already, so it is not repeated.
    if(typeof r.overlay==='string'&&(Array.isArray(r.added)||'state' in r||Array.isArray(r.focus))){const parent=(state.data.board||state.data).overlays?.[r.overlay]?.parent,names=list=>list.map(overlayName).map(esc).join(', '),on=Array.isArray(r.focus)?(r.focus.length?`Only ${names(r.focus)} is shown`:'All overlays are shown again'):r.state==='off'?`${esc(overlayName(r.overlay))} is hidden`:r.state==='on'?`${esc(overlayName(r.overlay))} is shown`:`${esc(overlayName(r.overlay))} is on this whiteboard`;
      return `<div class="result-verdict good">✓ ${on}.</div>`+(parent?`<p class="muted">It is part of ${esc(overlayName(parent))}.</p>`:'')+(r.active?.length?`<div class="row"><b>Shown now</b><br>${names(r.active)}</div>`:'')}
    if(!Array.isArray(r.templates)||Object.keys(r).length>1)return readable(result);const rows=r.templates.map(t=>`<button class="template-row" data-action="use-template" data-template="${esc(t.name)}"><b>${esc(t.name)}</b><span>${esc(t.description||'')}</span><small>${count(Number(t.blocks)||0,'block','blocks')}${t.slots?.length?` · slots for ${esc(t.slots.join(', '))}`:''}${t.builtin?' · built in':''}</small></button>`).join('');return rows?`<div class="template-list">${rows}</div><p class="muted">Pick one to place it with <code>/template apply</code>.</p>`:'<div class="empty-state">No templates yet. Save a layer as one with /template create.</div>'}
  /**
   * Input: value (any), depth (number)
   * Output: string (HTML)
   * Processing: Any other result in words instead of JSON: names and values, lists as bullets (one line for a thing with a name: the name, then its short facts), text of several lines as a code block.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function readable(value,depth=0){if(value==null||value==='')return '<span class="muted">none</span>';if(typeof value==='boolean')return value?'yes':'no';if(typeof value!=='object')return String(value).includes('\n')?`<pre>${esc(value)}</pre>`:esc(value);if(depth>20)return `<code>${esc(JSON.stringify(value))}</code>`;
    const label=k=>{const t=/^[a-z][a-z0-9_]*$/.test(k)?k.replaceAll('_',' '):k;return t===k&&!/^[a-z]+$/.test(k)?t:t.charAt(0).toUpperCase()+t.slice(1)};
    const plain=v=>v==null||typeof v!=='object'||(Array.isArray(v)&&v.every(x=>x==null||typeof x!=='object')),said=v=>typeof v==='boolean'?(v?'yes':'no'):Array.isArray(v)?v.join(', '):String(v),TITLES=['label','name','title','path','id'];
    const line=v=>{const title=v&&typeof v==='object'&&!Array.isArray(v)&&TITLES.find(k=>typeof v[k]==='string'&&v[k]);if(!title||!Object.values(v).every(plain)||JSON.stringify(v).length>400)return readable(v,depth+1);
      const rest=Object.keys(v).filter(k=>k!==title&&v[k]!=null&&v[k]!==''&&v[k]!==v[title]&&!(Array.isArray(v[k])&&!v[k].length));return `<b>${esc(v[title])}</b>${rest.length?`<br><small class="muted">${rest.map(k=>`${esc(label(k))}: ${esc(said(v[k]))}`).join(' · ')}</small>`:''}`};
    if(Array.isArray(value))return value.length?`<ul class="result-list">${value.map(v=>`<li>${line(v)}</li>`).join('')}</ul>`:'<span class="muted">none</span>';
    const keys=Object.keys(value);if(!keys.length)return '<span class="muted">none</span>';
    return `<dl class="result-fields">${keys.map(k=>`<div><dt>${esc(label(k))}</dt><dd>${readable(value[k],depth+1)}</dd></div>`).join('')}</dl>`}
  /**
   * Input: command (string: /overlay from NAME), needs (string[]: the blanks the template cannot do without)
   * Output: Promise<void>
   * Processing: Ask for what an overlay template needs filled in (which library, which folder), then add it. Its label, when it needs one, is the last part of what was typed.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function fillTemplate(command,needs){const ASKS={module:['Which library?','Files that import it are marked.','e.g. stripe'],path:['Which part of the project?','A folder or a pattern. Every file in it is marked.','e.g. src/billing/*']},key=needs.find(k=>k!=='label')||needs[0],named=text=>needs.includes('label')?{label:sentenceCase(text.split('/').filter(part=>/\w/.test(part)).pop()||text)}:{},[title,label,placeholder]=ASKS[key]||[`What is the ${key}?`,sentenceCase(key),''];$('#modal').close();
    await askText(title,{label,placeholder,ok:'Add overlay',run:text=>commandProblem(`${command} --set ${quoteArg(JSON.stringify({...named(text),[key]:text}))}`)})}
  const RESULT_TITLES=[[/^\/health\b/,'Project health'],[/^\/endpoint check\b/,'API connections'],[/^\/security scan\b/,'Security scan'],[/^\/snapshot\b/,'Snapshot']];
  /**
   * Input: command (string), confirm (boolean), prompt (string), onError ((error) => void | null), as ({op (string), args (object)} | null: the same thing as an operation, see sendCommand)
   * Output: Promise<boolean>
   * Processing: Run a slash command: ask first when it needs confirming, then refresh and say in one sentence what it did.
   *   /history with no block opens the project history, because the backend command only covers one block. A result
   *   that changes nothing, or that lists problems, is shown with resultHTML. An error is a toast, or goes to onError.
   *   A command still running is not sent again: a double click waits for the first one's answer.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function runCommand(command,confirm=false,prompt=command,onError=null,as=null){if(/^\/history$/i.test(command.trim())){showHistory();return Promise.resolve(true)}return once(`command ${tabs.active} ${confirm} ${command}`,()=>sendCommand(command,confirm,prompt,onError,as),()=>$$('[data-command]').filter(b=>b.dataset.command===command&&!b.closest('dialog')))}
  /**
   * Input: command (string), confirm (boolean), prompt (string), onError ((error) => void | null), as ({op (string), args (object)} | null)
   * Output: Promise<boolean>
   * Processing: The work of runCommand: send the command, show its answer. A command reads every word that starts with "--" as an option, so with a name like that it is sent as the operation (as). When the answer was lost but the server is there, the board is read again and the message says it may be done already.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function sendCommand(command,confirm,prompt,onError,as){try{const plain=!Object.values(as?.args||{}).some(v=>String(v).startsWith('--')),data=await request(plain?'command':'op',{method:'POST',body:JSON.stringify(plain?{command,confirm}:{...as,confirm})});if(data.status==='needs_confirmation'){openModal('Review before applying',`<p>${esc(data.message||'This command needs confirmation.')}</p>${data.preview&&Object.keys(data.preview).length?`<div class="review-preview" tabindex="0" aria-label="What will change">${readable(data.preview)}</div>`:''}<div class="modal-actions"><button class="secondary" data-action="close-modal">Cancel</button><button data-action="confirm-command" data-command="${esc(command)}"${plain?'':` data-as="${esc(JSON.stringify(as))}"`}>Review & apply</button></div>`,'CONFIRMATION REQUIRED');return false}record(prompt,data);await refresh();const changed=Object.keys(data.changes||{}).length>0,report=data.result?.problems?.length||data.result?.weak_spots?.length;if((!changed||report)&&data.result&&!data.result.saved&&!(data.result.diff||data.diff)){const view=resultView(command,data.result);if(view&&/^\/(rank|discover)\b/.test(command.trim())){quietCard(command,view);return true}openModal(RESULT_TITLES.find(([re])=>re.test(command))?.[1]||command.split(' ').slice(0,2).join(' '),`${data.notes?`<div class="row">${esc([].concat(data.notes).join(' '))}</div>`:''}${view?`${view}<details class="rv-raw"><summary>Raw result</summary><pre>${esc(JSON.stringify(data.result,null,2))}</pre></details>`:resultHTML(data.result)}`,'RESULT');return true}toast(resultSentence(command,data.result));const result=data.result||{};if(result.diff||data.diff){const diff=result.diff||data.diff,next=result.next||'';openModal('Review generated changes',`<p>Review this generated diff before it changes project files. Affected tests run in the backend sandbox.</p><pre>${esc(diff)}</pre>${result.tests?`<div class="row">Tests · ${result.tests.passed===false?'failed':'passed'} ${result.tests.passed===false&&result.tests.output?`<pre>${esc(result.tests.output)}</pre>`:''}</div>`:''}<div class="modal-actions"><button class="secondary" data-action="close-modal">Keep reviewing</button>${next.startsWith('/compile apply')?`<button data-action="apply-compile" data-command="${esc(next)}">Approve & apply</button>`:''}</div>`,'GENERATED CODE');}return true}catch(e){if(e.lost&&await refresh())e.message='The answer was lost, so this may already be done. Look at the board before trying again.';if(onError)onError(e);else toast(e.message,true);return false}}
  /**
   * Input: command (string), as ({op (string), args (object)} | null: see sendCommand)
   * Output: Promise<string>
   * Processing: Run a command for a dialog that stays open when it is refused: the reason, or nothing when it ran.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function commandProblem(command,as=null){let why='';await runCommand(command,false,command,e=>{why=e.message||'That did not work.'},as);return why}
  /**
   * Input: text (string | false)
   * Output: void
   * Processing: The card on the board while a project opens: what is happening, then it fades once the board is drawn.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function boardLoading(text){const card=$('#board-loading');if(!card)return;if(text===false){card.classList.add('done');setTimeout(()=>card.remove(),400);return}$('#board-loading-text').textContent=text}
  // Input: none  Output: none  Processing: A small note on the board naming the build-output folders (dist/, build/) left out, so a package that only ships built code is not missing without a word.
  function showHiddenNote(){const host=$('.canvas-hint');if(!host)return;let note=$('#hidden-build-note');const list=state.data?.hidden_build||[];
    if(!list.length){note?.remove();return}if(!note){note=document.createElement('span');note.id='hidden-build-note';note.className='hidden-build-note';host.append(note)}
    const total=list.reduce((n,r)=>n+r.files,0),first=list[0].folder,where=list.length===1?`${first}/`:`${first}/ and ${list.length-1} more folder${list.length>2?'s':''}`;
    note.textContent=` · ${total} file${total===1?'':'s'} in ${where} hidden (build output)`;note.title=list.map(r=>`${r.folder}/: ${r.files} code file${r.files===1?'':'s'}`).join('\n')}
  /**
   * Input: none
   * Output: Promise<object|null>
   * Processing: The open whiteboard's data, or null when the tab changed while it was on its way: an answer asked for
   *   before a tab switch (the first load's, a poll's, autoImport's) can land after the new tab's own answer, and drawn
   *   then it put the main board under the File explorer tab, or the File explorer under the main board's rules. When
   *   the first import finishes after a tab switch, the open tab is asked again (its first answer may predate the import);
   *   a dropped answer still starts that import, so the open tab is drawn at once rather than after it.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  async function boardOfTab(){const asked=tabs.active,data=await request('board');return tabs.active===asked?data:null}
  /**
   * Input: none
   * Output: Promise<boolean>
   * Processing: Read the open whiteboard and draw it; the project sync runs behind it and redraws when done. False when the server cannot be reached (goOffline says so).
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function refresh(){const asked=tabs.active;let data;try{data=await boardOfTab()}catch(error){if(tabs.active===asked){goOffline(error);boardLoading(false)}return false}
    if(!data)return await autoImport()?refresh():true;
    const whose=`${data.project||''}|${asked}`,sameBoard=refresh.whose===whose;if(refresh.whose&&refresh.whose!==whose)forgetGroups();refresh.whose=whose;
    state.data=data;state.online=true;state.demo=false;clearTimeout(goOffline.timer);const banner=$('#offline-banner');if(banner&&!banner.hidden){banner.hidden=true;if(connectEvents.source?.readyState===1)liveStatus('● Live','on')}useProject(data.project);$('#breadcrumbs').title=data.project||'';showProject();showHiddenNote();renderTabs();window.PlovaneStudio?.refresh?.();if(data.file_error&&data.file_error!==refresh.lastError)toast(data.file_error,true);refresh.lastError=data.file_error;
    const importing=autoImport.started?null:autoImport();
    if(tabs.active===MAIN_BOARD)try{localStorage.setItem(BOARD_CACHE_KEY,JSON.stringify(state.data))}catch(_){}
    if(sameBoard)leaveGoneBoard();  // another tab's board lacks the folder too, until switchPlo has left the sub-whiteboard
    render();applyFlash();syncEditor();markRunning();document.dispatchEvent(new CustomEvent('plovane:board'));
    // The board shows as soon as it is read; the project sync (POST explorer, seconds on a big project) runs behind it and
    // redraws when done. Only a board with nothing on it yet keeps the loading card, saying what is happening.
    const empty=!Object.keys(rawBlocks()).length;if(!(importing&&empty))boardLoading(false);  // autoImport words the card only when the sync is slow (not for an unchanged project); a stale reply (data.stale) is drawn like any other
    if(importing)importing.then(async ok=>{if(ok&&tabs.active===asked){await refresh();if(empty)fit()}else boardLoading(false)});return true}
  /**
   * Input: error (Error)
   * Output: void
   * Processing: The board could not be loaded: keep what is on screen (or show a saved copy, or the example), say so in a banner, and keep trying. The page makes room for the banner (--offline-room), so it never lies on the file tabs or a toolbar.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function goOffline(error){goOffline.code=error.code||'';state.online=false;liveStatus('○ Not connected','off');if(!state.data){const saved=store(BOARD_CACHE_KEY,null),cached=saved&&(!saved.file||saved.file===tabs.active)?saved:null;if(cached){state.data=cached;$('#breadcrumbs').title=cached.project||''}else state.data=demoBoard();render()}
    let banner=$('#offline-banner');if(!banner){banner=document.createElement('div');banner.id='offline-banner';banner.className='offline-banner';banner.setAttribute('role','alert');document.body.append(banner);new ResizeObserver(()=>document.body.style.setProperty('--offline-room',`${banner.offsetHeight&&banner.offsetHeight+16}px`)).observe(banner)}
    banner.innerHTML=`<span><b>${state.demo?'This is an example, not your project.':'Not connected: this may be out of date.'}</b> ${esc(error.code==='UNAUTHENTICATED'?'The whiteboard server was started again. Connecting to it…':error.message)}</span><button data-action="reconnect">Try again</button>`;banner.hidden=false;
    clearTimeout(goOffline.timer);goOffline.timer=setTimeout(reconnect,error.code==='UNAUTHENTICATED'&&!renewToken.failed?0:5000)}
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: A server that was started again gives its pages a new token, and this page still has the old one. Read it from the page's own address, as reloading would, so nothing typed here is lost. The live events are asked for again with it.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function renewToken(){const own=document.querySelector('meta[name="plovane-token"]'),was=TOKEN;
    try{const page=await fetch(location.pathname,{cache:'no-store'}),fresh=new DOMParser().parseFromString(await page.text(),'text/html').querySelector('meta[name="plovane-token"]')?.content;if(own&&fresh&&fresh!==TOKEN){TOKEN=own.content=fresh;if(connectEvents.source){connectEvents.source.close();connectEvents.source=null;connectEvents()}}}catch(_){/* reconnect says it cannot be reached */}
    renewToken.failed=TOKEN===was}
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Load the board again after a failure, and start whatever needs the server.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  async function reconnect(){if(goOffline.code==='UNAUTHENTICATED')await renewToken();if(!state.commands.length)try{state.commands=(await request('commands')).commands||[]}catch(_){}if(!state.data||state.demo)await loadBoards();const first=state.demo;if(!await refresh())return;if(first){nest.stack=[];render();fit()}connectEvents();if(!providerList.length)loadProviders()}
  // These only change what is shown, or read the board from the code again, but the server keeps them on the undo stack with the edits.
  const VIEW_OPS=new Set(['overlay.on','overlay.off','overlay.focus','role.use','base.use','setup.use','endpoint.check','endpoint.scan','health.check','project.refresh']);
  // This can be either: showing a file at another detail can drop step edits. An import is an edit: the ones the app makes by itself are not on the stack.
  const MAYBE_VIEW_OPS=new Set(['file.blocks']);
  /**
   * Input: on (boolean)
   * Output: void
   * Processing: Full screen view: only the whiteboard, filling the screen (the browser's full screen when it allows), fitted to the project and with the keyboard, with the cursor and the exit button fading while the mouse rests. Esc, F or the button leave it.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function relax(on){const body=document.body;if(on===body.classList.contains('relax'))return;body.classList.toggle('relax',on);body.classList.toggle('relax-idle',false);$$('.menu-wrap').forEach(x=>x.classList.toggle('open',false));
    if(on){$('#canvas-viewport').focus({preventScroll:true});const el=document.documentElement;if(el.requestFullscreen&&!document.fullscreenElement)el.requestFullscreen().catch(()=>{});relaxIdle()}
    else{clearTimeout(relax.timer);if(document.fullscreenElement&&document.exitFullscreen)document.exitFullscreen().catch(()=>{})}
    viewCache=null;requestAnimationFrame(()=>{viewCache=null;render();fit(true)})}
  /**
   * Input: none
   * Output: void
   * Processing: In full screen view, show the cursor and exit button on movement and fade them after three quiet seconds.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function relaxIdle(){if(!document.body.classList.contains('relax'))return;document.body.classList.toggle('relax-idle',false);clearTimeout(relax.timer);relax.timer=setTimeout(()=>document.body.classList.toggle('relax-idle',true),3000)}
  /**
   * Input: action (string)
   * Output: Promise<void>
   * Processing: Undo or redo one change, after any undo or redo still running, so pressing it twice quickly takes two steps in order, and after any command still being saved, so it is the one undone (or stepped past). It is a step of the whiteboard open now, whichever is open when its turn comes.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function history(action){const board=tabs.active,saving=[...running].filter(([key])=>/^command /.test(key)&&!/ \/(blocks generate|overlay suggest|rank|explain|diagram|prompt)/.test(key)).map(([,j])=>j.answer);return history.queue=Promise.allSettled([history.queue,...saving]).then(()=>stepHistory(action,board))}
  /**
   * Input: action (string), board (string: a whiteboard file)
   * Output: Promise<string | null>
   * Processing: The operation the next undo or redo on that whiteboard would act on, without doing it.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function nextInHistory(action,board){const data=await request('op',{method:'POST',quiet:true,headers:{'X-Plovane-Board':board},body:JSON.stringify({op:`history.${action}`,args:{},dry_run:true})});return data.result?.[`would_${action}`]||null}
  /**
   * Input: step ({op, at}: an undone or redone change), board (string: its whiteboard file)
   * Output: Promise<boolean>
   * Processing: Whether a change that can be either was only a view, from the server's log: a file shown at another
   *   detail, unless step edits were dropped for it. Unknown counts as an edit.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function onlyView(step,board){let rows=[];try{rows=(await request('log?last=1000',{quiet:true,headers:{'X-Plovane-Board':board}})).entries||[]}catch(_){return false}
    const at=Date.parse(step.at),after=r=>Date.parse(r.at)-at,same=rows.filter(r=>r.op===step.op&&r.ok!==false&&r.args&&after(r)>=0&&after(r)<=15000),soonest=Math.min(...same.map(after));
    return same.length>0&&same.filter(r=>after(r)===soonest).every(r=>!r.args.discard)}  // times are in whole seconds: of two in one second, either being an edit counts
  /**
   * Input: action (string), board (string: the whiteboard file it was asked for)
   * Output: Promise<void>
   * Processing: Undo or redo the last edit of that whiteboard, saying which one it was, and on which whiteboard when another one is open by then. Undo steps past changes to the view made since (VIEW_OPS, onlyView), and redo
   *   brings them back with the edit, so neither is used up on them; when nothing is left to undo they are put back.
   *   What the server undid says what it was: it can pass over a step by itself (a whiteboard or a file changed since).
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function stepHistory(action,board){const step=a=>request(a,{method:'POST',headers:{'X-Plovane-Board':board},body:'{}'}).then(d=>d?.result||d),here=()=>tabs.active===board,shown=()=>here()?JSON.stringify(state.data?.overlays?.active||[]):null,before=shown(),say=(text,error)=>toast(here()?text:`On “${boardLabel(board).replace(/^▤ /,'')}”: ${text}`,error);let skipped=0;const kept=[];
    try{let done=null;
      while(!done)try{const now=await step(action);kept.push(...(now.kept||[]));if(action==='undo'&&(VIEW_OPS.has(now.op)||MAYBE_VIEW_OPS.has(now.op)&&await onlyView(now,board)))skipped++;else done={...now,kept}}catch(e){while(skipped-->0)await step('redo');throw e}
      if(action==='redo')for(;;){const next=await nextInHistory('redo',board);if(!VIEW_OPS.has(next)&&!MAYBE_VIEW_OPS.has(next))break;const again=await step('redo');if(MAYBE_VIEW_OPS.has(next)&&!await onlyView(again,board)){await step('undo');break}}
      nest.code={};await refresh();if(done.files?.length)await window.PlovaneWorkbench?.refreshFiles?.();
      say(resultSentence(`/${action}`,done)+(skipped&&before&&shown()&&shown()!==before?' Overlays are as they were then; redo brings both back.':''))}
    catch(e){await refresh();say(e.message,true)}}
  const BATCH_KEY='plovane-batch-names';  // kept in the browser, so that a reload and another window know them too
  /**
   * Input: command (string, such as "/agent configure"), from (number: when it was sent, ms)
   * Output: void
   * Processing: Remember what a batch sent by the page was for, so that undoing it says that and not "/batch". The server gives an undone change by the second it was made in.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function nameBatch(command,from){try{localStorage.setItem(BATCH_KEY,JSON.stringify([...store(BATCH_KEY,[]),{command,from:Math.floor(from/1000)*1000,to:Date.now()}].slice(-100)))}catch(_){/* no room: it says /batch */}}
  const batchName=at=>{const t=Date.parse(at);return store(BATCH_KEY,[]).findLast(b=>b.from<=t&&t<=b.to)?.command||''};
  /**
   * Input: command (string), result (object)
   * Output: string
   * Processing: One plain sentence for what a command just did, for the common commands; "Done." otherwise. A file that gave no blocks says so; the result does not tell why.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function resultSentence(command,result){const r=result||{},n=(x,one,many)=>`${x} ${x===1?one:many}`;
    if(r.action==='undo'||r.action==='redo'){const label=(r.op==='batch'&&batchName(r.at))||(state.commands||[]).find(c=>c.op===r.op)?.command||r.op||'the last change';return `${r.action==='undo'?'Undid':'Redid'} ${label}${r.files?.length?` (${n(r.files.length,'file','files')} restored)`:''}.${[[true,'drawn on since it was made','drawn on since they were made'],[false,'changed since','changed since']].map(([board,one,many])=>{const kept=(r.kept||[]).filter(f=>f.endsWith('.plo')===board);return kept.length?` ${kept.slice(0,3).join(', ')}${kept.length>3?` and ${kept.length-3} more`:''} ${kept.length===1?`was ${one}, so it stays`:`were ${many}, so they stay`}.`:''}).join('')}`}
    if(r.message)return r.message;
    if('healthy' in r)return r.healthy?'Project health: no problems found.':`Project health: ${n(r.problems?.length||0,'problem','problems')} found.`;
    if(r.saved&&r.path)return `Saved the snapshot “${r.saved}”.`;
    if('scanned' in r&&'found' in r)return `Security scan: ${r.found?n(r.found,'weak spot','weak spots'):'no weak spots'} in ${n(r.scanned,'file','files')}.`;
    if('problems' in r&&'checked' in r)return r.problems.length?`${n(r.problems.length,'API problem','API problems')} found.`:'All API connections check out.';
    if('routes' in r&&'arrows' in r)return `Found ${n(r.routes,'API route','API routes')} and ${n(r.arrows,'call','calls')} to them.`;
    if('files_found' in r)return `Imported ${n(r.files_found,'file','files')}.`;
    if(r.detail&&r.steps&&!r.steps.length)return `Nothing in ${r.file.split('/').pop()} can be shown as ${r.detail===1?'functions':'steps'}. It may have no functions, or a syntax error.`;
    return r.id?`Done: ${r.id}.`:'Done.'}

  function promptCommand(text){
    const v=text.trim();if(!v)return;
    if(v.startsWith('/'))return v;
    let m=v.match(/\b(?:add|create)\s+(?:an?\s+)?(service|server|database|queue|external|folder|group|agent)\s+(?:called|named)\s+["“]?([^"”]+?)["”]?\s*$/i);
    if(m){const kind=m[1].toLowerCase(),name=m[2].trim();if(kind==='folder')return `/folder create ${quoteArg(name)}`;if(kind==='agent')return `/agent add "${name}"`;const layer=['service','server','database','queue','external'].includes(kind)?1:2;return `/block add ${kind} "${name}" --layer ${layer}`}
    m=v.match(/\b(?:add|create)\s+(?:a\s+)?file\s+(?:at\s+)?["“]?([\w./-]+)["”]?\s*$/i);if(m)return `/file create ${quoteArg(m[1])}`;
    m=v.match(/\bconnect\s+["“]?([\w./-]+)["”]?\s+to\s+["“]?([\w./:-]+)["”]?/i);if(m)return `/connect ${quoteArg(m[1])} -> ${quoteArg(m[2])} --type api`;
    if(/\b(scan|security scan|check for vulnerabilities)\b/i.test(v))return '/scan';
    if(state.selected)return `/block edit ${state.selected} "${v.replaceAll('"','\\"')}"`;
    return `/rank "${v.replaceAll('"','\\"')}" --k 5`;
  }
  /**
   * Input: none (reads the prompt input)
   * Output: void
   * Processing: Run what is in the prompt box: a slash command, or a plain-English request to the whiteboard AI. The box empties while it runs; a prompt that fails comes back. Adding an agent opens the add-agent sheet with its name, to choose its access.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function submitPrompt(){const input=$('#prompt-input'),text=input.value.trim();if(!text)return;if(!text.startsWith('/')&&state.planning){toast('Plovane is still working on your last request. Your new one stays in the box.',true);return}if(/^\/filetree\b/i.test(text)){input.value='';resizePrompt();$('#autocomplete').hidden=true;layout.sideOpen=!layout.sideOpen;applyLayout();toast(`File tree ${layout.sideOpen?'opened':'closed'}.`);return}if(/^\/whiteboards?\b/i.test(text)){input.value='';resizePrompt();$('#autocomplete').hidden=true;openMissionControl();return}const adding=(promptCommand(text)||'').match(/^\/agent\s+add((?:\s+(?!--)\S+)*)\s*$/i);if(adding&&window.PlovaneStudio){input.value='';resizePrompt();$('#autocomplete').hidden=true;window.PlovaneStudio.newAgent({name:adding[1].trim().replace(/^(["'])(.*)\1$/,'$2')});return}input.value='';resizePrompt();$('#autocomplete').hidden=true;if(text.startsWith('/'))runCommand(text,false,text).then(ok=>{if(!ok)keepPrompt(text)});else planPrompt(text)}
  /**
   * Input: text (string)
   * Output: void
   * Processing: Put a prompt that did not run back in the box, unless something new was typed there meanwhile. One for Atlas keeps saying so when an agent's tab was opened since (agent-chat.js addressed).
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function keepPrompt(text){const input=$('#prompt-input');if(!text||input.value.trim())return;input.value=text.startsWith('/')?text:window.PlovaneChat?.addressed?.(text)??text;input.dispatchEvent(new Event('input'));$('#autocomplete').hidden=true}
  // A plain-English prompt runs straight away: the server gives the AI the code as background context, applies its
  // whiteboard commands as one undoable change, and only stops to ask before deleting something.
  // Each step is announced as a "plovane:prompt" event, so the bottom chat (agent-chat.js) can show the conversation.
  function promptEvent(detail){document.dispatchEvent(new CustomEvent('plovane:prompt',{detail}))}
  /**
   * Input: prompt (string), typed (string: what to put back in the box if it fails; '' when it was typed somewhere else)
   * Output: Promise<boolean> (false when Atlas did not get it or could not answer)
   * Processing: Send a plain-English request to the whiteboard AI and apply its answer. On failure the text returns to the box, and a missing or refused key is flagged so the chat offers to add one.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function planPrompt(prompt,typed=prompt){if(state.planning){toast('Plovane is still working on your last request.',true);return false}state.planning=true;$('#send-prompt').classList.add('busy');promptEvent({prompt,status:'sent'});try{const data=await request('prompt/run',{method:'POST',body:JSON.stringify({prompt,provider:$('#provider-select')?.value||'anthropic'})});await promptDone(prompt,data)}catch(error){promptEvent({prompt,status:'error',text:error.message,key:error.code==='LLM_UNAVAILABLE'&&/\bkey\b/i.test(error.message)});toast(error.message,true);keepPrompt(typed);return false}finally{state.planning=false;$('#send-prompt').classList.remove('busy')}return true}
  async function promptDone(prompt,data,runId){if(data.status==='needs_confirmation'){promptEvent({prompt,status:'needs_confirmation',text:data.message||'This change removes something.',commands:data.commands||[],run_id:data.run_id});state.pendingPrompts=state.pendingPrompts||{};state.pendingPrompts[data.run_id]={prompt,tokens:data.tokens||{}};openModal('Confirm before deleting',`<p>${esc(data.message||'This change removes something.')}</p><pre>${esc((data.commands||[]).join('\n'))}</pre><div class="modal-actions"><button class="secondary" data-action="close-modal">Cancel</button><button data-action="confirm-prompt-plan" data-plan-id="${esc(data.run_id)}">Confirm</button></div>`,'CONFIRMATION REQUIRED');return}if($('#modal').open)$('#modal').close();const usage=data.tokens||{},tokens=Number(usage.input_tokens||0)+Number(usage.output_tokens||0);state.log.unshift({prompt,at:new Date().toISOString(),tokens,token_usage:usage,kind:'prompt',result:data.summary||'Applied'});state.log=state.log.slice(0,100);localStorage.setItem('plovane-prompt-history',JSON.stringify(state.log));$('#token-count').textContent=`${state.log.reduce((n,x)=>n+(x.tokens||0),0)} tokens`;await refresh();promptEvent({prompt,status:'done',text:data.summary||'Done.',commands:data.commands||[],run_id:runId});toast(data.status==='unchanged'?(data.summary||'Nothing to change on the board.'):`${data.summary||'Done.'} (⌘Z undoes it)`)}
  async function applyPromptPlan(runId,confirm=false){const pending=state.pendingPrompts?.[runId];if($('#modal').open)$('#modal').close();if(!pending){toast('That change was already applied, or is too old to confirm. Ask again if you still want it.',true);return}if(pending.running)return;pending.running=true;try{const data=await request('prompt/run',{method:'POST',body:JSON.stringify({run_id:runId,confirm:true})});delete state.pendingPrompts[runId];await promptDone(pending.prompt,data,runId)}catch(error){pending.running=false;promptEvent({prompt:pending.prompt,status:'error',text:error.message});toast(error.message,true)}}
  /**
   * Input: none (reads layout)
   * Output: void
   * Processing: Set the side bar, prompt panel and corner sizes from the saved layout and remember it. A side bar dragged wide is drawn narrower in a narrow window, so its buttons and handle stay in reach, and wide again when there is room. The prompt's part of the panel is only made taller while the chat is not in it; the text box takes that room.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function applyLayout(){const root=document.documentElement,side=`min(${layout.sideWidth}px, max(180px, 100vw - 56px))`;root.style.setProperty('--sidebar-width',side);root.style.setProperty('--sidebar-visible-width',layout.sideOpen?side:'0px');const tall=$('.prompt-dock').classList.contains('has-chat')?Math.min(PROMPT_FULL,layout.bottomHeight):layout.bottomHeight;root.style.setProperty('--prompt-height',`${layout.bottomOpen?tall:0}px`);root.style.setProperty('--prompt-grow',`${layout.bottomOpen?Math.max(0,tall-PROMPT_FULL):0}px`);root.style.setProperty('--corner-overlap',`${layout.sideOpen&&layout.bottomOpen?layout.overlap:0}px`);$('#sidebar').classList.toggle('collapsed',!layout.sideOpen);$('.prompt-dock').classList.toggle('closed',!layout.bottomOpen);const reopen=$('#prompt-reopen');if(reopen)reopen.hidden=layout.bottomOpen;if(!layout.bottomOpen){$('#cli-panel').classList.remove('open');$('.prompt-dock').classList.remove('cli-open');document.body.classList.remove('cli-open');const button=$('[data-action="toggle-cli"]');button.classList.remove('active');button.setAttribute('aria-expanded','false')}localStorage.setItem('plovane-whiteboard-layout',JSON.stringify(layout))}
  function toggleSide(){layout.sideOpen=!layout.sideOpen;applyLayout()}
  function toggleBottom(){layout.bottomOpen=!layout.bottomOpen;applyLayout()}
  // setTheme: Input theme name (light, dark or plovane). Output none. Processing marks the body, remembers the choice, gives the Plovane theme its gold accent and repaints the grid. Changed by: Claude Code. Date: 2026-12-16
  function setTheme(theme){if(!['light','dark','plovane'].includes(theme))theme='light';document.body.dataset.theme=theme;localStorage.setItem('plovane-theme',theme);if(theme==='plovane')setAccent('gold');else if(localStorage.getItem('plovane-accent')==='gold')setAccent('purple');gridPaint.key='';updateGrid();$$('[data-theme-pick]').forEach(b=>{const on=b.dataset.themePick===theme;b.classList.toggle('selected',on);b.setAttribute('aria-pressed',String(on))})}
  // Each theme color: itself, its pale version, and the text on it where white cannot be read.
  const accents={red:['#D94A4A','#FCE8E6'],white:['#B7BDC8','#F2F3F5','#20242c'],orange:['#E77928','#FFF0E3'],yellow:['#FCCE03','#FFF6CC','#20242c'],green:['#25845F','#E7F5ED'],blue:['#397BD1','#E8F1FE'],purple:['#7357E8','#F0EDFF'],tan:['#A87845','#F5EBDD'],gold:['#B0852F','#F6EDD9']};
  function setAccent(name){const colors=accents[name]||accents.purple;document.documentElement.style.setProperty('--accent',colors[0]);document.documentElement.style.setProperty('--accent-soft',colors[1]);document.documentElement.style.setProperty('--on-accent',colors[2]||'#fff');localStorage.setItem('plovane-accent',name)}
  function openSettings(){const theme=document.body.dataset.theme||'light',selected=localStorage.getItem('plovane-accent')||'purple';openModal('Settings',`<button class="library-link" data-action="connections">AI providers and API keys…</button><div class="settings-section"><b>Appearance</b><small>Plovane is warm paper and gold, like the logo.</small><div class="theme-picks">${[['light','Light'],['dark','Dark'],['plovane','Plovane']].map(([k,l])=>`<button type="button" class="theme-pick ${theme===k?'selected':''}" data-theme-pick="${k}" aria-pressed="${theme===k}"><i class="tp-${k}"></i>${l}</button>`).join('')}</div></div><div class="settings-section"><b>Theme color</b><small>Choose your accent color.</small><div class="theme-colors">${Object.entries(accents).map(([name,colors])=>`<button class="theme-color ${selected===name?'selected':''}" type="button" data-theme-color="${name}" aria-pressed="${selected===name}" title="${name[0].toUpperCase()+name.slice(1)}"><span style="--swatch:${colors[0]}"></span>${name[0].toUpperCase()+name.slice(1)}</button>`).join('')}</div></div><div class="settings-section"><b>Grid</b><label class="settings-row" for="grid-toggle"><span>Show grid</span><input class="theme-switch" id="grid-toggle" type="checkbox" ${preferences.gridVisible?'checked':''}></label><label class="settings-control">Spacing <output>${preferences.gridSpacing}px</output><input id="grid-spacing" type="range" min="12" max="36" step="2" value="${preferences.gridSpacing}"></label><label class="settings-control">Contrast <output>${Math.round(preferences.gridContrast*100)}%</output><input id="grid-contrast" type="range" min="25" max="100" step="5" value="${Math.round(preferences.gridContrast*100)}"></label></div><div class="settings-section"><b>Canvas behavior</b><label class="settings-control">Zoom sensitivity <output>${Math.round(preferences.zoomSensitivity*100)}%</output><input id="zoom-sensitivity" type="range" min="50" max="200" step="10" value="${Math.round(preferences.zoomSensitivity*100)}"></label><label class="settings-control">Pan gesture<select id="pan-mode"><option value="drag" ${preferences.panMode==='drag'?'selected':''}>Drag canvas</option><option value="space" ${preferences.panMode==='space'?'selected':''}>Space + drag</option></select></label></div><div class="settings-section"><b>Code display</b><label class="settings-control">Font size <output>${preferences.codeFontSize}px</output><input id="code-font-size" type="range" min="10" max="20" step="1" value="${preferences.codeFontSize}"></label><label class="settings-control">Syntax theme<select id="code-theme"><option value="auto" ${preferences.codeTheme==='auto'?'selected':''}>Match appearance</option><option value="light" ${preferences.codeTheme==='light'?'selected':''}>Light</option><option value="dark" ${preferences.codeTheme==='dark'?'selected':''}>Dark</option></select></label></div>`,'')}
  function bottomResizeBounds(){const header=$('.topbar').getBoundingClientRect().height,chat=parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--chat-h'))||0,available=Math.max(0,innerHeight-header-chat),min=Math.min(PROMPT_MIN,Math.max(80,available*.45)),canvasMin=Math.min(220,Math.max(0,available-min));return{min,max:Math.max(min,available-canvasMin)}}
  function bindBottomResize(handle){let drag=null;const stop=e=>{if(!drag||(e?.pointerId!=null&&e.pointerId!==drag.id))return;drag=null;document.body.classList.remove('dock-resizing');window.removeEventListener('pointermove',move,true);window.removeEventListener('pointerup',stop,true);window.removeEventListener('pointercancel',stop,true);window.removeEventListener('blur',stop);document.removeEventListener('visibilitychange',onVisibility)};const move=e=>{if(!drag||e.pointerId!==drag.id)return;if(!(e.buttons&1)){stop();return}drag.lastY=e.clientY;const bounds=bottomResizeBounds();layout.bottomOpen=true;layout.bottomHeight=Math.max(bounds.min,Math.min(bounds.max,drag.height+drag.y-e.clientY));applyLayout()};const onVisibility=()=>{if(document.hidden)stop()};const resize=()=>{const height=bottomResizeBounds(),next=Math.max(height.min,Math.min(height.max,layout.bottomHeight));if(next!==layout.bottomHeight){layout.bottomHeight=next;if(drag){drag.height=next;drag.y=drag.lastY}applyLayout()}};handle.addEventListener('pointerdown',e=>{if(e.button!==0)return;e.preventDefault();e.stopPropagation();drag={id:e.pointerId,y:e.clientY,lastY:e.clientY,height:layout.bottomHeight};document.body.classList.add('dock-resizing');try{handle.setPointerCapture(e.pointerId)}catch(_){}window.addEventListener('pointermove',move,true);window.addEventListener('pointerup',stop,true);window.addEventListener('pointercancel',stop,true);window.addEventListener('blur',stop);document.addEventListener('visibilitychange',onVisibility)});window.addEventListener('resize',resize);new ResizeObserver(resize).observe($('.workspace'));resize()}
  function bindPanelResize(handle,kind){if(kind==='bottom'){bindBottomResize(handle);return}let start=null;handle.addEventListener('pointerdown',e=>{e.preventDefault();e.stopPropagation();start={x:e.clientX,y:e.clientY,width:$('#sidebar').getBoundingClientRect().width||layout.sideWidth,height:layout.bottomHeight,overlap:layout.overlap};handle.setPointerCapture(e.pointerId)});handle.addEventListener('pointermove',e=>{if(!start)return;if(!(e.buttons&1)){stop();return}if(kind==='side'){const width=start.width+e.clientX-start.x;if(width<80){layout.sideOpen=false}else{layout.sideOpen=true;layout.sideWidth=Math.max(180,Math.min(440,width))}}else{layout.overlap=Math.max(0,Math.min(180,start.overlap+start.x-e.clientX))}applyLayout()});const stop=()=>{start=null};handle.addEventListener('pointerup',stop);handle.addEventListener('pointercancel',stop);window.addEventListener('blur',stop)}
  // In a low window the side bar scrolls as a whole, and its edge stays beside it. When it stops doing so (the prompt panel shrinks, the CLI closes) it goes back to its top without a scroll event. Its buttons at the end take one line when the window is low or the panel leaves it little height, so that files stay in sight.
  {const side=$('#sidebar'),follow=()=>{const over=side.style.getPropertyValue('--dock-over'),room=side.clientHeight-(parseFloat(over)||0);if(room)side.classList.toggle('low',(over||!document.body.classList.contains('dock-auto'))&&(innerHeight<=700||room<430));const by=side.scrollTop,to=by?`translateY(${by}px)`:'',edge=$('#side-resize');if(edge.style.transform!==to)edge.style.transform=to};side.addEventListener('scroll',follow,{passive:true});new ResizeObserver(follow).observe(side);document.addEventListener('plovane:dock',follow)}
  bindPanelResize($('#side-resize'),'side');bindPanelResize($('#bottom-resize'),'bottom');bindPanelResize($('#corner-resize'),'corner');applyLayout();document.addEventListener('plovane:chatplace',applyLayout);{const picked=localStorage.getItem('plovane-accent');setTheme(localStorage.getItem('plovane-theme')||'light');setAccent(picked||localStorage.getItem('plovane-accent')||'purple')}applyCodePreferences();$('#workspace-name').textContent=localStorage.getItem('plovane-workspace-name')||'Workspace';
  function setTab(tab){state.tab=tab;$$('.side-tab').forEach(x=>x.classList.toggle('active',x.dataset.tab===tab));renderSidebar()}
  /**
   * Input: none
   * Output: string
   * Processing: The date and time now as text that is safe in a file name, to the second.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function stamp(){const d=new Date(),two=n=>String(n).padStart(2,'0');return `${d.getFullYear()}-${two(d.getMonth()+1)}-${two(d.getDate())} ${two(d.getHours())}-${two(d.getMinutes())}-${two(d.getSeconds())}`}
  /**
   * Input: none
   * Output: Promise<string | null>
   * Processing: Ask for a snapshot's name and save it. A name already used is refused, because saving would replace that snapshot; a dry run of restoring it tells whether it exists.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function saveSnapshot(){return askText('Save a snapshot',{undo:false,label:'Name',value:`snapshot ${stamp()}`,ok:'Save',note:'Saves how the board looks now, under this name.',run:async name=>{const taken=await request('op',{method:'POST',body:JSON.stringify({op:'history.snapshot',args:{name,restore:true},dry_run:true})}).then(()=>true,e=>{if(e.code==='NOT_FOUND')return false;if(e.code)return true;throw e});return taken?`There is already a snapshot called “${name}”. Choose another name to keep both.`:commandProblem(`/snapshot ${quoteArg(name)}`,{op:'history.snapshot',args:{name}})}})}
  /**
   * Input: id (string)
   * Output: Promise<string | null>
   * Processing: Ask for a block's new name. A folder or file is renamed on disk and a function in the code, so the dialog says what will change before it happens.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function renameBlock(id){const b=boardBlocks()[id];if(!b)return Promise.resolve(null);const path=['file','folder'].includes(b.kind)&&b.path?b.path.replace(/^\/+|\/+$/g,''):'',inCode=['function','class'].includes(b.kind)&&!!(b.meta?.file||b.path);
    const note=path?name=>`This renames the ${b.kind} on disk: ${path} becomes ${[...path.split('/').slice(0,-1),name||'…'].join('/')}, and every import that points at it is rewritten in your other files. ⌘Z undoes all of it.`:inCode?`This renames the ${b.kind} in your code too, everywhere it is used. ⌘Z undoes all of it.`:'';
    return askText(path?`Rename ${path}?`:'Rename block',{label:'New name',value:b.name||'',ok:path?`Rename the ${b.kind} and fix imports`:inCode?'Rename in the code':'Rename',note,run:name=>name===b.name?'':commandProblem(`/block rename ${quoteArg(id)} ${quoteArg(name)}`,{op:'block.rename',args:{block:id,name}})})}
  /**
   * Input: text (string), from (string: the block the arrow starts at)
   * Output: object[]
   * Processing: The blocks on this whiteboard with that name, as the person sees it; other capitals only when none is written the same.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function blocksCalled(text,from){const all=Object.values(state.data?.board?.blocks||{}).filter(b=>!unseen(b)),same=all.filter(b=>b.name===text),found=same.length?same:all.filter(b=>(b.name||'').toLowerCase()===text.toLowerCase());return found.length>1?found.filter(b=>b.id!==from):found}
  const connectLine=(from,to)=>`/connect ${quoteArg(from)} -> ${quoteArg(to)} --type api`;
  /**
   * Input: from (string: a block's id)
   * Output: Promise<void>
   * Processing: Ask for the block to connect to. The server looks for an id before a name, and an id can be another block's old name, so a name is looked up here and its id sent; anything else goes as typed. When several blocks have the name, ask which one.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function connectTo(from){let found=[];await askText('Connect to a block',{label:'Name or id of the other block',ok:'Connect',run:to=>{found=blocksCalled(to,from);return found.length>1?'':commandProblem(connectLine(from,found[0]?.id||to))}});if(found.length<2)return;
    const all=state.data.board.blocks,where=b=>b.path||(all[b.parent]?`in ${all[b.parent].name}`:'at the top of the whiteboard');
    openModal('Which one?',`<p>${found.length} blocks are called “${esc(found[0].name)}”. Choose the one to connect to.</p><div class="board-picks">${found.map(b=>`<button class="board-pick" data-action="connect-to" data-from="${esc(from)}" data-to="${esc(b.id)}"><b>${esc(b.name)}</b><small>${esc(`${b.kind} · ${where(b)} · id ${b.id}`)}</small></button>`).join('')}</div>`,'CONNECT')}
  function menuClick(action){if(action==='toggle-cli'){const panel=$('#cli-panel'),open=!panel.classList.contains('open'),button=$('[data-action="toggle-cli"]');panel.classList.toggle('open',open);$('.prompt-dock').classList.toggle('cli-open',open);document.body.classList.toggle('cli-open',open);button.classList.toggle('active',open);button.setAttribute('aria-expanded',String(open));if(open)$('#cli-panel iframe').contentWindow.postMessage({type:'plovane-cli-focus'},location.origin)}else if(action==='home'){if(window.plovaneDesktop?.goHome)window.plovaneDesktop.goHome().catch(error=>toast(error.message,true));else toast('Home page opens inside the Plovane desktop app.',true)}else if(action==='relax')relax(!document.body.classList.contains('relax'));else if(action==='undo'||action==='redo')history(action);else if(action==='zoom-in')zoomAt(state.scale*1.18);else if(action==='zoom-out')zoomAt(state.scale/1.18);else if(action==='fit')fit(true);else if(action==='toggle-sidebar')toggleSide();else if(action==='toggle-bottom-bar')toggleBottom();else if(action==='settings')openSettings();else if(action==='edit-workspace-name'){const current=$('#workspace-name').textContent,save=value=>{if(value){$('#workspace-name').textContent=value;localStorage.setItem('plovane-workspace-name',value)}};askText('Workspace name',{value:current,ok:'Save'}).then(save)}else if(action==='close-modal')$('#modal').close();else if(action==='snapshot'||action==='save')saveSnapshot();else if(action==='import')runCommand('/project import');else if(action==='new-file')askText('New file',{label:'Path in the project',value:'src/new_module.py',ok:'Create',run:path=>commandProblem(`/file create ${pathArg(path)}`)});else if(action==='github')showGit();else if(action==='human-edit')askText('Record a hand edit',{undo:false,label:'What did you change?',value:'Manual edit',ok:'Record',run:note=>commandProblem(`/snapshot ${quoteArg(`human edit ${stamp()}: ${note.replaceAll('"','\'')}`)}`)});else if(action==='commands'||action==='command-list')showCommands();else if(action==='history')showHistory();else if(action==='shortcuts')openModal('Keyboard shortcuts','<div class="row">Enter · Run prompt</div><div class="row">/ · Browse slash commands</div><div class="row">/filetree · Toggle the file tree sidebar (closed by default)</div><div class="row">/whiteboards · Open Mission Control</div><div class="row">⌃⇧ Space · Toggle Mission Control (all whiteboards)</div><div class="row">⌘ Z · Undo</div><div class="row">⇧ ⌘ Z or ⌘ Y · Redo</div><div class="row">In a text box, ⌘ Z undoes your typing</div><div class="row">Tab to the board, then Arrow keys · Move between blocks</div><div class="row">Enter · Show the marked block\'s details</div><div class="row">⇧ Enter · Zoom into it</div><div class="row">Esc · Go up a level</div><div class="row">Scroll · Zoom canvas</div><div class="row">Drag canvas · Pan</div><div class="row">Drag a block\'s title bar · Move it into a folder or service (moves the file too)</div><div class="row">Drag a block\'s edge dot · Connect it to another block</div>','HELP');else if(action==='about')openModal('Plovane Whiteboard','<p>An agentic coding workspace. Verified library code, the project graph, and your prompts meet on one infinite canvas.</p>','ABOUT');else if(action==='attach')showAttach();else if(action==='sidebar-menu')openModal('Workspace options','<button data-command="/project import">Import existing project</button> &nbsp; <button data-command="/history">View project history</button>','WORKSPACE');else if(action==='connect'&&state.selected)connectTo(state.selected);else if(action==='edit'&&state.selected)renameBlock(state.selected);else if(action==='info'&&state.selected)openBlock(state.selected);else if(action==='open-code'&&state.selected)showCode(state.selected)}
  function showCommands(){const list=state.commands;openModal('Slash commands',list.length?list.map(c=>`<div class="row"><code>${esc(c.command)}</code> <span class="muted">${esc(c.summary||'')}</span><br><button data-run-example="${esc(c.example||c.command)}">${esc(c.example||c.command)}</button></div>`).join(''):'<p>Connect to the whiteboard backend to load its full command reference.</p>','COMMAND REFERENCE')}
  async function showHistory(){try{const result=await request('log?last=100'),entries=result.entries||[];const rows=entries.map(x=>({prompt:x.args?.prompt||x.op||'Operation',tokens:x.args?.token_usage?.input_tokens||0,at:x.at,kind:x.op==='prompt.provenance'?'Prompt':'operation'}));const all=[...state.log,...rows].sort((a,b)=>new Date(b.at||0)-new Date(a.at||0));openModal('Project history',all.map(x=>`<div class="row"><b>${x.kind==='human'?'Human edit':x.kind==='operation'?'Backend operation':'Prompt'}</b> · ${esc(x.tokens||0)} tokens<br>${esc(x.prompt||'')}<br><span class="muted">${x.at?new Date(x.at).toLocaleString():''}</span></div>`).join('')||'<p>No project changes recorded yet.</p>','SERVER HISTORY')}catch(error){toast(error.message,true)}}
  function handleAction(node){if(extraAction(node))return;if(node.dataset.action==='confirm-prompt-plan')applyPromptPlan(node.dataset.planId,true);else if(node.dataset.action==='confirm-command'||node.dataset.action==='apply-compile'){const command=node.dataset.command,input=$('#prompt-input');$('#modal').close();runCommand(command,true,command,null,JSON.parse(node.dataset.as||'null')).then(ok=>{if(ok&&input.value.trim()===command){input.value='';resizePrompt()}})}else if(node.dataset.needs)fillTemplate(node.dataset.command,node.dataset.needs.split(' '));else if(node.dataset.command)runCommand(node.dataset.command);else if(node.dataset.action)menuClick(node.dataset.action);else if(node.dataset.runExample)runCommand(node.dataset.runExample)}
  function resizePrompt(){const t=$('#prompt-input');t.style.height='auto';t.style.height=`${Math.min(78,t.scrollHeight)}px`}
  /**
   * Input: typed (string), limit (number)
   * Output: object[]
   * Processing: Commands close to a mistyped one ("/blok" finds /block ...): the first word within two letters of a command's.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function nearCommands(typed,limit){const head=typed.slice(1).toLowerCase().split(/\s+/)[0];if(head.length<2)return[];
    const dist=(a,b)=>{const d=Array.from({length:a.length+1},(_,i)=>[i]);for(let j=1;j<=b.length;j++)d[0][j]=j;for(let i=1;i<=a.length;i++)for(let j=1;j<=b.length;j++)d[i][j]=Math.min(d[i-1][j]+1,d[i][j-1]+1,d[i-1][j-1]+(a[i-1]===b[j-1]?0:1));return d[a.length][b.length]};
    return state.commands.map(c=>({c,d:dist(head,c.command.slice(1).split(' ')[0].toLowerCase())})).filter(x=>x.d<=Math.min(2,Math.floor(head.length/2))).sort((x,y)=>x.d-y.d).slice(0,limit).map(x=>x.c)}
  /**
   * Input: box (HTMLElement)
   * Output: void
   * Processing: Sit the command menu right above the prompt box, lined up with it.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function placeMenu(box){const r=document.querySelector('.prompt-box')?.getBoundingClientRect();if(!r||!r.width)return;box.style.left=`${r.left}px`;box.style.bottom=`${innerHeight-r.top+6}px`;box.style.width=`${Math.min(620,r.width)}px`}
  /**
   * Input: none (reads the prompt input)
   * Output: none (fills the command list and places it on top of the prompt box)
   * Processing: Commands matching what is typed; while a command's arguments are being typed that command and its summary stay listed (not a library search), and the list sits on the prompt box wherever the dock is.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function autocomplete(){const input=$('#prompt-input'),box=$('#autocomplete'),v=input.value;if(!v.startsWith('/')){box.hidden=true;return}const groupAliases={blocks:'block',endpoints:'endpoint',layers:'layer',agents:'agent',services:'service',files:'file',folders:'folder',arrows:'arrow',templates:'template',connections:'connection'};const normalize=value=>{const [head,...tail]=value.toLowerCase().split(/\s+/);return [`/${groupAliases[head.slice(1)]||head.slice(1)}`,...tail].join(' ')};const q=normalize(v);const isGroupQuery=[...Object.keys(groupAliases),...Object.values(groupAliases)].includes(q.slice(1));const limit=isGroupQuery?30:9;const typing=state.commands.filter(c=>q.startsWith(normalize(c.command)+' ')).sort((x,y)=>y.command.length-x.command.length).slice(0,1);const list=typing.length?typing:state.commands.filter(c=>normalize(c.command).startsWith(q)||c.command.toLowerCase().includes(v.toLowerCase())||c.summary?.toLowerCase().includes(v.toLowerCase())).slice(0,limit);const shown=list.length?list:nearCommands(v,limit);box.innerHTML=(shown.length?shown.map(c=>`<button data-example="${esc(typing.length?v:(c.example||c.command))}"><span>${esc(c.command)} <small>${esc(c.summary||'')}</small></span><small>↵</small></button>`):[`/rank "${esc(v.slice(1))}" --k 5`].map(c=>`<button data-example="${esc(c)}"><span>${esc(c)} <small>Search verified library</small></span><small>↵</small></button>`)).join('');box.hidden=false;placeMenu(box);$$('button',box).forEach(b=>b.onclick=()=>{input.value=b.dataset.example;box.hidden=true;input.focus()})}
  /**
   * Input: none
   * Output: none
   * Processing: Close the open menu. An item reached with the keyboard gives the focus to the menu's button first, so a dialog opened from it has a place to give the focus back to.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function closeMenus(){ const at=document.activeElement;if(at?.closest('.menu-wrap.open .menu-pop')&&at.matches(':focus-visible'))$('.menu-trigger',at.closest('.menu-wrap')).focus();$$('.menu-wrap').forEach(w=>{w.classList.remove('open');$('.menu-trigger',w).setAttribute('aria-expanded','false')}) }
  function openMenu(wrap){closeMenus();wrap.classList.add('open');$('.menu-trigger',wrap).setAttribute('aria-expanded','true')}
  document.addEventListener('focusout',e=>{const menu=e.target.closest?.('.menu-wrap.open');if(menu&&e.relatedTarget&&!menu.contains(e.relatedTarget))closeMenus()});  // Tab past the last item closes the menu
  document.addEventListener('click',e=>{const trigger=e.target.closest('.menu-trigger');if(trigger){const wrap=trigger.closest('.menu-wrap');if(wrap.classList.contains('open'))closeMenus();else openMenu(wrap);return}if(!e.target.closest('.menu-wrap')||e.target.closest('.menu-pop button'))closeMenus();const tab=e.target.closest('.side-tab');if(tab)setTab(tab.dataset.tab);const action=e.target.closest('[data-action],[data-command],[data-run-example]');if(action?.matches('a[href="#"]'))e.preventDefault();if(action)handleAction(action);if(e.target.id==='canvas-viewport'||e.target.id==='connections'||e.target.id==='blocks'){hidePopup();state.selected=null;render()}});
  // The panel grows when it wakes, after the first letters are typed: keep the command list on top of the prompt box as it moves.
  {const follow=()=>{const box=$('#autocomplete');if(!box.hidden)placeMenu(box)},dock=$('.prompt-dock');new ResizeObserver(follow).observe(dock);dock.addEventListener('transitionend',follow)}
  // The command list belongs to the prompt box: pressing or focusing anything else closes it, whatever that click does next.
  for(const kind of ['pointerdown','focusin'])document.addEventListener(kind,e=>{const box=$('#autocomplete');if(!box.hidden&&!e.target.closest?.('#autocomplete,.prompt-box'))box.hidden=true},true);

  // Tools under the prompt stay folded behind "More": most things are asked of Atlas. Input: click. Output: none.
  // Processing: toggles the row open, remembering the choice. Changed by: Claude Code. Date: 2026-12-16
  (()=>{const row=$('.prompt-tools'),more=$('[data-tools-more]');if(!row||!more)return;const set=open=>{row.classList.toggle('open',open);more.setAttribute('aria-expanded',String(open));more.querySelector('span').textContent=open?'Less':'More';localStorage.setItem('plovane-tools-open',open?'1':'')};set(!!localStorage.getItem('plovane-tools-open'));more.addEventListener('click',()=>set(!row.classList.contains('open')))})();
  document.addEventListener('change',e=>{if(e.target.id==='theme-toggle')setTheme(e.target.checked?'dark':'light')});
  $('#modal').addEventListener('click',e=>{if(e.target===$('#modal'))$('#modal').close()});
  $('#modal-body').addEventListener('input',e=>{const id=e.target.id;if(id==='grid-spacing'){preferences.gridSpacing=Number(e.target.value);e.target.previousElementSibling.value=`${preferences.gridSpacing}px`;updateGrid()}else if(id==='grid-contrast'){preferences.gridContrast=Number(e.target.value)/100;e.target.previousElementSibling.value=`${e.target.value}%`;updateGrid()}else if(id==='zoom-sensitivity'){preferences.zoomSensitivity=Number(e.target.value)/100;e.target.previousElementSibling.value=`${e.target.value}%`}else if(id==='code-font-size'){preferences.codeFontSize=Number(e.target.value);e.target.previousElementSibling.value=`${preferences.codeFontSize}px`;applyCodePreferences()}if(['grid-spacing','grid-contrast','zoom-sensitivity','code-font-size'].includes(id))savePreferences()});
  $('#modal-body').addEventListener('change',e=>{const id=e.target.id;if(id==='grid-toggle'){preferences.gridVisible=e.target.checked;updateGrid()}else if(id==='pan-mode')preferences.panMode=e.target.value;else if(id==='code-theme'){preferences.codeTheme=e.target.value;applyCodePreferences()}if(['grid-toggle','pan-mode','code-theme'].includes(id))savePreferences()});
  $('#modal-body').addEventListener('click',e=>{const pick=e.target.closest('[data-theme-pick]');if(pick){setTheme(pick.dataset.themePick);const acc=localStorage.getItem('plovane-accent');$$('[data-theme-color]',$('#modal-body')).forEach(item=>{const on=item.dataset.themeColor===acc;item.classList.toggle('selected',on);item.setAttribute('aria-pressed',String(on))});return}const button=e.target.closest('[data-theme-color]');if(!button)return;setAccent(button.dataset.themeColor);$$('[data-theme-color]',$('#modal-body')).forEach(item=>{const selected=item===button;item.classList.toggle('selected',selected);item.setAttribute('aria-pressed',String(selected))})});
  $$('.menu-wrap').forEach(wrap=>wrap.addEventListener('pointerenter',()=>{
    if($$('.menu-wrap.open').length)openMenu(wrap)
  }));
  const workspaceName=$('#workspace-name');workspaceName.addEventListener('blur',()=>{if(window.PlovaneSecretBox?.takeFrom?.(workspaceName)){workspaceName.textContent=localStorage.getItem('plovane-workspace-name')||projectName();return}const value=workspaceName.textContent.trim()||projectName();workspaceName.textContent=value;if(value===projectName())localStorage.removeItem('plovane-workspace-name');else localStorage.setItem('plovane-workspace-name',value)});workspaceName.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();workspaceName.blur()}if(e.key==='Escape'){workspaceName.textContent=localStorage.getItem('plovane-workspace-name')||projectName();workspaceName.blur()}});
  $('#send-prompt').onclick=submitPrompt;$('#prompt-input').addEventListener('input',()=>{resizePrompt();autocomplete()});$('#prompt-input').addEventListener('keydown',e=>{const box=$('#autocomplete'),rows=box.hidden?[]:$$('button',box),at=rows.findIndex(b=>b.classList.contains('active'));
    if(rows.length&&(e.key==='ArrowDown'||e.key==='ArrowUp')){e.preventDefault();const next=at<0?(e.key==='ArrowDown'?0:rows.length-1):(at+(e.key==='ArrowDown'?1:-1)+rows.length)%rows.length;rows.forEach((b,i)=>b.classList.toggle('active',i===next));rows[next].scrollIntoView({block:'nearest'});return}
    if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();const typed=e.target.value.trim(),known=/^\/(filetree|whiteboards?|history)$/i.test(typed)||state.commands.some(c=>c.command.toLowerCase()===typed.toLowerCase()),pick=rows[at]||(/^\/\S*$/.test(typed)&&!known?rows.find(b=>!b.classList.contains('dc-suggest')):null);if(pick)pick.click();else submitPrompt()}
    if(e.key==='Escape')box.hidden=true});$('#autocomplete').onclick=e=>{const b=e.target.closest('[data-example]');if(b){$('#prompt-input').value=b.dataset.example;$('#autocomplete').hidden=true;$('#prompt-input').focus()}};
  const viewport=$('#canvas-viewport');viewport.addEventListener('wheel',e=>{e.preventDefault();
    // The scroll that opened a file keeps coming for a moment; drop it so the code stays put until the next gesture.
    const now=performance.now(),same=now-nest.wheelAt<180;nest.wheelAt=now;if(nest.hold&&same&&e.deltaY<=0)return;nest.hold=false;
    state.fitted=false;const r=viewport.getBoundingClientRect(),top=focusEntry();if(top.leaf&&!e.ctrlKey&&!e.metaKey){nest.target=null;state.x-=e.deltaX;state.y-=e.deltaY;clampLeaf(state);applyCamera();return}takeAim(e.clientX-r.left,e.clientY-r.top,e.deltaY<0);zoomAt(state.scale*Math.exp(-e.deltaY*(e.ctrlKey?.01:.0015)*preferences.zoomSensitivity),e.clientX-r.left,e.clientY-r.top)},{passive:false});
  // A double-click zooms; it must not also select the words under it (or, after the redraw, the whole page). Text in
  // the code reader, panels and inputs stays selectable.
  const SELECTABLE='input,textarea,select,[contenteditable],.code-editor,.cv-root,.cv-line,.op-reader,pre,code';
  viewport.addEventListener('mousedown',e=>{if(e.detail>1&&!e.target.closest(SELECTABLE))e.preventDefault()},true);
  viewport.addEventListener('dblclick',e=>{if(e.target.closest(SELECTABLE))return;const s=getSelection();if(s&&!s.isCollapsed&&(viewport.contains(s.anchorNode)||viewport.contains(s.focusNode)))s.removeAllRanges()},true);
  viewport.addEventListener('pointerdown',e=>{if(e.button!==0||e.target.closest('.zoom-controls,.minimap,.selection-popup,.focus-bar,button,.code-editor,.block-tray,.ex-legend,[draggable="true"]')||(preferences.panMode==='space'&&!spacePressed))return;state.drag={x:e.clientX,y:e.clientY,sx:state.x,sy:state.y,id:e.pointerId,moved:false}});
  viewport.addEventListener('pointermove',e=>{const d=state.drag;if(!d)return;if(!(e.buttons&1)){endPan();return}if(!d.moved&&Math.hypot(e.clientX-d.x,e.clientY-d.y)<4)return;if(!d.moved){d.moved=true;state.fitted=false;viewport.classList.add('panning');viewport.setPointerCapture(d.id);hidePopup()}state.x=d.sx+e.clientX-d.x;state.y=d.sy+e.clientY-d.y;clampLeaf(state);applyTransform()});
  viewport.addEventListener('pointerup',()=>{if(state.drag?.moved){const stop=ev=>{ev.stopPropagation();ev.preventDefault()};window.addEventListener('click',stop,{capture:true,once:true});setTimeout(()=>window.removeEventListener('click',stop,{capture:true}),0)}endPan()});
  /**
   * Input: none
   * Output: void
   * Processing: Stop dragging the board. Also runs when the browser takes the pointer away (a block dragged from the tray, a touch gesture, the window losing focus), so the board never follows a mouse with no button held.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function endPan(){state.drag=null;viewport.classList.remove('panning')}
  for(const lost of ['pointercancel','lostpointercapture','dragstart'])viewport.addEventListener(lost,endPan);window.addEventListener('blur',endPan);
  /**
   * Input: e (PointerEvent)
   * Output: void
   * Processing: Centre the board on the point of the overview map that was clicked or dragged to.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function miniGo(e){const m=nest.mini,box=$('.mini-inner').getBoundingClientRect(),top=focusEntry(),v=viewSize();if(!m?.k)return;endBlend();const x=Math.max(0,Math.min(top.w,(e.clientX-box.left-m.ox)/m.k)),y=Math.max(0,Math.min(top.h,(e.clientY-box.top-m.oy)/m.k));
    state.fitted=false;nest.anchor=null;nest.pendingEnter=null;nest.target=null;hidePopup();Object.assign(state,clampLeaf({x:v.w/2-x*state.scale,y:v.h/2-y*state.scale,scale:state.scale}));applyCamera()}
  const minimap=$('#minimap');minimap.addEventListener('pointerdown',e=>{if(e.button!==0)return;e.preventDefault();e.stopPropagation();try{minimap.setPointerCapture(e.pointerId)}catch(_){}miniGo(e)});
  minimap.addEventListener('pointermove',e=>{if((e.buttons&1)&&minimap.hasPointerCapture?.(e.pointerId))miniGo(e)});minimap.addEventListener('dblclick',e=>e.stopPropagation());
  viewport.addEventListener('click',e=>{if(!e.target.closest('.nest-card,.nest-tile,.selection-popup,.focus-bar,.minimap')){state.selected=null;$$('#blocks .nest-card.selected').forEach(x=>x.classList.toggle('selected',false));hidePopup()}});
  /**
   * Input: none (watches the canvas size)
   * Output: void
   * Processing: Remember the canvas size, and fit the board again when it changes (the stylesheets arriving
   *   after the first draw, the window or a side panel resizing), unless the person has moved the camera since.
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  let lastViewport={w:0,h:0};new ResizeObserver(()=>{viewCache={w:viewport.clientWidth||1000,h:viewport.clientHeight||600};const v=viewCache;if(Math.abs(v.w-lastViewport.w)<2&&Math.abs(v.h-lastViewport.h)<2)return;lastViewport=v;if(!state.data||state.fitted===false)return;if(nest.stack.length===1)nest.stack=[];render();fit(false)}).observe(viewport);
  viewport.addEventListener('dblclick',e=>{if(!e.target.closest('.nest-card,.nest-tile,.focus-bar'))fit(true)});window.addEventListener('resize',()=>{hidePopup();if(nest.stack.length===1)nest.stack=[];render()});
  // Whether Escape was pressed with something open above the board: that layer closes, and the board stays put.
  let escapedLayer=false;
  /**
   * Input: e (KeyboardEvent)
   * Output: void
   * Processing: Escape does one thing: it drops what is being dragged, else leaves full screen, else closes what is on top (closeTop). A dialog and Agent memory have an Escape of their own, and so does a field being typed in, a file being edited in the reader or its find bar; the prompt box gives it up once its suggestions are closed.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function escapeKey(e){if(e.key!=='Escape'||telling)return;const used=()=>{e.preventDefault();e.stopImmediatePropagation()};
    if(!document.dispatchEvent(new CustomEvent('plovane:canceldrag',{cancelable:true}))){used();return}
    escapedLayer=!!$('dialog[open]');if(escapedLayer)return;
    const top=openLayers().filter(l=>!l.backOnly).pop();if(!document.body.classList.contains('relax')&&top){
      if(top.node.id==='memory-board'){escapedLayer=true;return}
      const at=e.target.closest?.('.cv-find,.code-panel textarea,.op-panel input,.op-panel textarea,.op-panel select');if(at&&top.node.contains(at)){escapedLayer=true;return}
      if(!top.above&&isEditing(e.target)&&!e.target.matches('#prompt-input,select')&&!top.node.contains(e.target)&&!top.node.closest('.block-tray')?.contains(e.target))return}
    if(closeTop())used()}
  window.addEventListener('keydown',escapeKey,true);
  /**
   * Input: e (KeyboardEvent)
   * Output: void
   * Processing: The board's shortcuts, and the keys that move between its blocks (kbKey). They never act while the person types in a field or a dialog or sheet is open.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function boardKey(e){if(telling)return;const editing=isEditing(e.target),mod=e.metaKey||e.ctrlKey,mission=$('#mission-control');
    if(e.code==='Space'&&e.ctrlKey&&e.shiftKey&&!editing){e.preventDefault();mission.hidden?openMissionControl():closeMissionControl();return}
    if(e.key==='Escape'){if(escapedLayer||window.PlovaneWorkbench?.shown)return;if(!editing&&$('#code-editor').hidden){if(nest.stack.length>1&&blendOK())flyBack(nest.stack.length-2);else if(leave())fit(true)}return}
    if(editing||layerOpen())return;
    if(kbKey(e)){e.preventDefault();return}
    if(e.code==='Space'){spacePressed=true;if(preferences.panMode==='space'&&!e.target.closest?.('button,[role=button],a'))e.preventDefault()}
    else if(mod&&!e.altKey&&['z','y'].includes(e.key.toLowerCase())){e.preventDefault();history(e.key.toLowerCase()==='y'||e.shiftKey?'redo':'undo')}
    else if(!mod&&!e.altKey&&e.key.toLowerCase()==='f'){e.preventDefault();relax(!document.body.classList.contains('relax'))}
    else if(e.key==='/'&&!mod){e.preventDefault();if(!layout.bottomOpen){layout.bottomOpen=true;applyLayout()}const input=$('#prompt-input');input.focus();if(!input.value.trim()){input.value='/';input.dispatchEvent(new Event('input'))}}}
  window.addEventListener('keydown',boardKey);window.addEventListener('keyup',e=>{if(e.code==='Space')spacePressed=false});window.addEventListener('blur',()=>{spacePressed=false});document.addEventListener('fullscreenchange',()=>{if(!document.fullscreenElement&&document.body.classList.contains('relax'))relax(false)});document.addEventListener('mousemove',relaxIdle,{passive:true});
  state.log=[].concat(store('plovane-prompt-history',[])).filter(x=>x&&typeof x==='object').slice(0,100);$('#token-count').textContent=`${state.log.reduce((n,x)=>n+(x.tokens||0),0)} tokens`;
  /* ---- Browser Back and Forward ----
   * Each zoom level is one entry in the browser's history, so Back goes up a level and Forward goes in again.
   * `up` is how many entries just before this one are its own parents: going up in the page walks back over
   * them instead of adding entries, so Back and the Up button never disagree. `at` numbers the entries, so Back with a
   * dialog or the editor open can close that and return to the entry it left. `guard` marks the entry noteLayers added
   * on a fresh page; the next level entered takes its place. */
  const nav={last:null,up:0,at:window.history.state?.plovane?.at||0,timer:0,ours:0,applying:0,guard:!!window.history.state?.plovane?.guard};
  /**
   * Input: none
   * Output: object
   * Processing: Where the person is: the whiteboard file, the folder sub-whiteboard and the blocks zoomed into, with each one's height on the canvas.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function herePlace(){return {plo:tabs.active,sub:boards.active,path:nest.stack.slice(1).map(e=>e.id),heights:nest.stack.slice(1).map(e=>e.h)}}
  /**
   * Input: none
   * Output: void
   * Processing: Record the level shown as soon as the redraw's own work is done (switching boards draws twice), so Back never skips a level just entered.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function notePlace(){clearTimeout(nav.timer);if(!nav.applying)nav.timer=setTimeout(recordPlace,0)}
  /**
   * Input: none
   * Output: void
   * Processing: Add a history entry for each level entered, or step back over the entries of the levels left.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function recordPlace(){if(nav.applying||nav.ours||!state.data)return;const was=nav.last,now=herePlace(),save=(how,place)=>{if(how==='pushState'){if(nav.guard&&window.history.state?.plovane?.guard)how='replaceState';else nav.at++;nav.guard=false}window.history[how]({plovane:{...place,up:nav.up,at:nav.at}},'')};nav.last=now;
    if(!was){nav.up=0;save('replaceState',now);return}
    const board=was.plo===now.plo&&was.sub===now.sub;let same=0;while(board&&same<was.path.length&&was.path[same]===now.path[same])same++;
    if(board&&same===was.path.length&&same===now.path.length)return;
    if(board&&same===now.path.length&&was.path.length-same<=nav.up){ourStep();window.history.go(same-was.path.length);return}
    const deeper=board&&same===was.path.length;for(let n=Math.min(now.path.length,same+1);n<=now.path.length;n++){nav.up=deeper||n>same+1?nav.up+1:0;save('pushState',{...now,path:now.path.slice(0,n)})}}
  /**
   * Input: place ({plo, sub, path, up})
   * Output: Promise<void>
   * Processing: Show a recorded place again: its whiteboard, then each block zoomed into that still exists. Anything covering the board closes, so the change is seen.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function goToPlace(place){const turn=nav.applying=Date.now()+Math.random();clearTimeout(nav.timer);endBlend();if($('#modal').open)$('#modal').close();if(!$('#mission-control').hidden)closeMissionControl();closeDiagram();if(window.PlovaneWorkbench?.shown)window.PlovaneWorkbench.show(false);
    if(place.plo!==tabs.active&&tabs.all.includes(place.plo))await switchPlo(place.plo);if(turn!==nav.applying)return;
    if(place.sub!==boards.active&&boards.list.some(b=>b.id===place.sub))switchBoard(place.sub,{animate:false});
    hidePopup();state.selected=null;nest.target=null;nest.stack=nest.stack.slice(0,1);focusEntry();
    const all=boardBlocks(),inside=(id,top)=>{if(top==null)return true;for(let b=all[id],n=0;b&&n<40;b=all[drawnParent(b)],n++)if(drawnParent(b)===top)return true;return false};
    // A card in a group is entered straight from the board, so a level need not be a direct child of the one before it.
    for(const [n,id] of (place.path||[]).entries()){if(!all[id]||!enterable(id)||!inside(id,focusEntry().id))break;nest.stack.push({id,w:FRAME_W,h:place.heights?.[n]||focusEntry().h})}
    render();fit();fadeIn();clearTimeout(nav.timer);nav.applying=0;nav.last=herePlace();nav.up=place.up||0;nav.at=place.at??nav.at;window.history.replaceState({plovane:{...nav.last,up:nav.up,at:nav.at}},'')}
  /**
   * Input: none
   * Output: boolean (whether something was open)
   * Processing: Back closes what is open before it moves the board, the topmost first: a dialog (one that is busy may stay), else the top layer (closeTop).
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function closeLayer(){const box=$$('dialog[open]').pop();if(box){if(box.dispatchEvent(new Event('cancel',{cancelable:true})))box.close();return true}return closeTop(true)}
  // Back on a fresh page (nav.guard) stays on the entry it reached: nothing was left, only closed. One that could not close needs its entry again.
  window.addEventListener('popstate',e=>{const place=e.state?.plovane;if(nav.ours){clearTimeout(nav.timer);nav.ours=0;nav.up=place?.up||0;nav.at=place?.at??nav.at;notePlace();return}if(!place||!state.data)return;
    const moved=(place.at??nav.at)-nav.at,guarded=nav.guard;if(moved&&closeLayer()){if(guarded&&place.at===0){nav.guard=false;nav.at=0;setTimeout(noteLayers,0);return}ourStep();window.history.go(-moved);return}if(place.guard||nav.guard)nav.guard=!!place.guard;goToPlace(place)});
  (async()=>{request('commands').then(d=>{state.commands=d.commands||[]},()=>{});await loadBoards();  // the command list loads beside the board, not before it
  await refresh();fit();$('.ex-legend')?.setAttribute('tabindex','0');  // explorer.js's overlay legend is a one-line pill until pointed at or focused (whiteboard.css)
  const back=['back_forward','reload'].includes(performance.getEntriesByType?.('navigation')[0]?.type)&&window.history.state?.plovane;if(back&&state.online)await goToPlace(back);if(state.online){connectEvents();loadProviders()}})();

  /* ---- Live updates, AI agents and connectors ---- */
  /**
   * Input: none
   * Output: string
   * Processing: The open project's folder name.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function projectName(){const p=String(state.data?.project||'');return p.split(/[\\/]/).filter(Boolean).pop()||'project'}
  /**
   * Input: file (object), folder (object)
   * Output: boolean
   * Processing: Whether a file block sits inside a folder block, by parent or path.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function inFolder(file,folder){if(file.parent)return file.parent===folder.id;const fp=(folder.path||folder.name||'').replace(/\/$/,'');return !!fp&&(file.path||'').startsWith(fp+'/')}
  /**
   * Input: provider (string)
   * Output: string
   * Processing: Display name for a provider id.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function providerLabel(provider){return {anthropic:'Claude',deepseek:'DeepSeek',openai:'OpenAI'}[provider]||'Claude'}
  /**
   * Input: none
   * Output: void
   * Processing: Put the real project name in the top bar and workspace heading, but not over a workspace name being typed.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function showProject(){const name=projectName();$('.project-name').textContent=name;$('.project-name').title=state.data?.project||'';if(!localStorage.getItem('plovane-workspace-name')&&document.activeElement!==$('#workspace-name'))$('#workspace-name').textContent=name;$('.github-card small').textContent=name}
  /**
   * Input: none
   * Output: void
   * Processing: Briefly highlight blocks the last live change touched.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function applyFlash(){if(!flashIds.size)return;const ids=flashIds;flashIds=new Set();ids.forEach(id=>{const n=document.querySelector(`#blocks [data-block="${CSS.escape(id)}"],#blocks [data-tile="${CSS.escape(id)}"]`);if(n){n.classList.add('agent-flash');setTimeout(()=>n.classList.remove('agent-flash'),2600)}})}
  /**
   * Input: text (string), kind (string)
   * Output: void
   * Processing: Show the live connection state in the prompt bar.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function liveStatus(text,kind){const el=$('#live-status');if(el){el.textContent=text;el.dataset.kind=kind}}
  /**
   * Input: event (object)
   * Output: void
   * Processing: Add a change or agent step to the activity feed and redraw it when visible.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function pushActivity(event){activity.unshift(event);if(activity.length>200)activity.length=200;const badge=$('#activity-badge');if(badge&&state.tab!=='activity'){badge.hidden=false;badge.textContent=String(Math.min(99,Number(badge.textContent||0)+1))}if(state.tab==='activity'&&state.data)renderSidebar()}
  /**
   * Input: none
   * Output: void
   * Processing: Subscribe to the server's live events; redraw on every change, whoever made it, and when a widget's live value changes. An undo or redo does not say which files it restored, so all shown code is read again.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function connectEvents(){if(!window.EventSource||connectEvents.source)return;const source=connectEvents.source=new EventSource(`${API}/events${TOKEN&&API_ORIGIN!==window.location.origin?`?token=${encodeURIComponent(TOKEN)}`:''}`);  // same origin: the server's httpOnly events cookie signs the stream in, so no token in the URL (or the server log)
    const schedule=()=>{clearTimeout(refreshTimer);refreshTimer=setTimeout(refresh,120)};
    // One stream for the whole page: every module listens for "plovane:event" instead of opening its own.
    ['change','external','agent','live','task'].forEach(kind=>source.addEventListener(kind,ev=>{try{document.dispatchEvent(new CustomEvent('plovane:event',{detail:{kind,...JSON.parse(ev.data)}}))}catch(_){}}));
    source.addEventListener('hello',()=>{state.live=true;liveStatus('● Live','on');if(!state.online)schedule()});
    source.addEventListener('change',ev=>{const e=JSON.parse(ev.data);pushActivity(e);if(e.op==='board.new'||e.op==='board.make')loadBoards();if(e.board&&e.board!==tabs.active&&!e.changes?.agents){if(e.actor&&e.actor!=='user')toast(`${actorName(e.actor)} in ${boardLabel(e.board)}: ${e.command||e.op}`);return}if(/^history\./.test(e.op||''))nest.code={};(e.changes?.files||[]).forEach(f=>delete nest.code[f]);const b=e.changes?.blocks||{};[...(b.added||[]),...(b.changed||[])].forEach(id=>flashIds.add(id));if(e.actor&&e.actor!=='user')toast(`${actorName(e.actor)}: ${e.command||e.op}`);schedule()});
    source.addEventListener('external',ev=>{const e=JSON.parse(ev.data);pushActivity(e);loadBoards();if(e.board&&e.board!==tabs.active&&e.board!==MAIN_BOARD)return;nest.code={};schedule()});
    source.addEventListener('agent',ev=>agentEvent(JSON.parse(ev.data)));
    source.addEventListener('widget',()=>schedule());  // a widget's live value or an agent's light changed
    source.onerror=()=>{state.live=false;liveStatus('○ Reconnecting…','off');if(source.readyState===2){source.close();connectEvents.source=null}checkServer()}}
  /**
   * Input: none
   * Output: void
   * Processing: The live connection dropped: unless it is back within a moment, read the board again. An answer means only the live events are gone; none means the server is, and refresh then shows the banner and keeps trying (goOffline).
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function checkServer(){clearTimeout(checkServer.timer);checkServer.timer=setTimeout(async()=>{if((state.live&&navigator.onLine)||!state.online)return;if(await refresh())connectEvents()},BLIP_MS)}
  const BLIP_MS=1200;
  window.addEventListener('offline',checkServer);window.addEventListener('online',()=>{if(!state.online)reconnect()});
  /**
   * Input: event (object)
   * Output: void
   * Processing: Track an AI run's progress from its live events (the whiteboard AI shows as Atlas).
   * Changed by: Claude Code
   * Date: 2026-12-14
   */
  function agentEvent(e){if(e.run){const r=runs[e.run]||(runs[e.run]={id:e.run,agent:e.actor,status:'running',steps:0});if(e.type==='started')Object.assign(r,{provider:e.provider,model:e.model,prompt:e.prompt});if(e.type==='command')r.steps+=1;if(e.type==='finished'){r.status=e.status;toast(`${actorName(e.actor)} ${e.status==='done'?'finished':e.status}${e.error?`: ${e.error}`:''}`,e.status==='error')}}if(e.type!=='tool')pushActivity(e);if(state.tab==='agents'&&state.data)renderSidebar()}
  /**
   * Input: e (object)
   * Output: string
   * Processing: One activity feed row (the whiteboard AI shows as Atlas).
   * Changed by: Claude Code
   * Date: 2026-12-14
   */
  function activityRow(e){const who=actorName(e.actor)||'another process',time=e.at?new Date(e.at).toLocaleTimeString():'';let what;if(e.kind==='external')what='Board changed outside this window';else if(e.kind==='agent'){what=e.type==='started'?`Started (${esc(providerLabel(e.provider))}): ${esc(e.prompt||'')}`:e.type==='thought'?esc(e.text||''):e.type==='command'?`${e.ok?'✓':'✗'} <code>${esc(e.command||'')}</code>${e.error?` <span class="muted">${esc(e.error)}</span>`:''}`:e.type==='finished'?`Finished · ${esc(e.status)}${e.summary?` · ${esc(e.summary)}`:''}${e.error?` · ${esc(e.error)}`:''}`:e.type==='token'?`API token issued for ${esc(e.agent)}`:esc(e.type||'')}else what=`<code>${esc(e.command||e.op||'')}</code>`;return `<div class="activity-row ${e.actor&&e.actor!=='user'?'by-agent':''}"><div><b>${esc(who)}</b><span class="muted"> · ${esc(time)}</span></div><div>${what}</div></div>`}
  /**
   * Input: none
   * Output: string
   * Processing: The Activity tab: every live change and AI step, newest first.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function activityPanel(){const badge=$('#activity-badge');if(badge){badge.hidden=true;badge.textContent=''}return `<div class="side-section-title">LIVE ACTIVITY <span id="live-status-side" class="muted">${activity.length}</span></div>${activity.length?activity.map(activityRow).join(''):'<div class="empty-state">Changes from you, the CLI and AI agents appear here as they happen.</div>'}`}
  /**
   * Input: agent (object)
   * Output: string
   * Processing: A readable summary of an agent's grants.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function grantsText(agent){const g=agent.grants||[],r=agent.regions||[];if(!g.length&&!r.length)return 'No access yet';return [...g.map(x=>`${x.path&&x.path!=='.'?x.path:'whole project'}: ${x.mode}`),...r.map(x=>`area ${x.area.join(',')}: ${x.mode}`)].join(' · ')}
  /**
   * Input: board (object)
   * Output: string
   * Processing: The Agents tab: agents with their access, connect and run buttons, and running AI jobs.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function agentsPanel(board){const agents=Object.values(board.agents||{}),active=Object.values(runs).filter(r=>r.status==='running');return `<div class="side-section-title">AI AGENTS <button data-action="agent-new" title="Add an AI agent (or drag ✦ from the palette onto the board)">＋</button></div><button class="library-link ai-run-link" data-action="ai-run">✦ Let Claude or DeepSeek build</button>${active.map(r=>`<div class="agent-card running"><span class="agent-avatar">⟳</span><div><b>${esc(r.agent)}</b><small>${esc(providerLabel(r.provider))} · ${r.steps} commands</small></div><button class="access-chip" data-action="stop-run" data-run="${esc(r.id)}">Stop</button></div>`).join('')}${agents.length?agents.map(a=>`<div class="agent-card"><span class="agent-avatar">◉</span><div><b>${esc(a.name)}</b><small>${esc(grantsText(a))}</small></div></div><div class="agent-actions"><button data-action="agent-grant" data-agent="${esc(a.name)}">Permissions</button><button data-action="agent-connect" data-agent="${esc(a.name)}">Connect</button><button data-action="agent-revoke" data-agent="${esc(a.name)}">Revoke key</button></div>`).join(''):`<div class="empty-state">No agents yet. Drag <b>✦ AI agent</b> from the palette onto the board, or add one here. The CLI works too: <code>plovane agent add claude</code></div><button class="library-link" data-action="agent-new">✦ Add an AI agent</button>`}<button class="library-link" data-action="connections">⚙ AI providers</button>`}
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Load which AI providers have keys and fill the provider picker, choosing one that has a key.
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  async function loadProviders(){try{providerList=(await request('providers')).providers||[];const sel=$('#provider-select');if(sel){const keep=sel.value||localStorage.getItem('plovane-provider')||'anthropic';sel.innerHTML=providerList.map(p=>`<option value="${esc(p.provider)}">${esc(p.label)}${p.configured?'':p.own?' (not running)':' (no key)'}</option>`).join('');const ready=providerList.filter(p=>p.configured),pick=ready.find(p=>p.own)||ready.find(p=>p.provider===keep)||ready[0]||providerList.find(p=>p.provider===keep)||providerList[0];if(pick){sel.value=pick.provider;localStorage.setItem('plovane-provider',pick.provider)}sel.title=ready.length?'The AI used for prompts, summaries and explanations':'No AI key yet: summaries, line-by-line English and the rest work for free. Add a key to use the AI (optional).'}}catch(_){}}
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: The connections dialog: provider keys for Plovane's AI, the code library over MCP, and API use.
   * Changed by: Claude Code
   * Date: 2026-12-12
   */
  async function showConnections(){await loadProviders();openModal('AI providers and connections',`<div class="settings-section"><b>API keys</b><small>Used for plain-English prompts and AI agent runs. Saved on this machine in ~/.plovane/keys.json, readable only by you.</small>${providerList.filter(p=>!p.own).map(p=>`<div class="provider-row"><span><b>${esc(p.label)}</b> <span class="muted">${esc(p.model)}</span><br><small class="${p.configured?'ok-text':'muted'}">${p.configured?'Connected':'No key'}</small></span><input type="password" id="key-${esc(p.provider)}" placeholder="${p.configured?'Replace key':'Paste API key'}" autocomplete="off"><button data-action="save-key" data-provider="${esc(p.provider)}">Save</button></div>`).join('')}</div><div class="settings-section"><b>Claude Code, Claude Desktop or Cursor</b><small>Only Plovane changes the whiteboard. Code those tools write is picked up from your files, and Plovane's AI redraws the diagram from it. They can search Plovane's code library over MCP:</small><pre>claude mcp add plovane -- plovane mcp</pre></div><div class="settings-section"><b>From the terminal</b><pre>plovane agent run "add a payments service" --provider deepseek\nplovane wb "/block add service payments"</pre><b>Your own code (HTTP API)</b><small>Get a key with Connect on an agent, then send it as a Bearer token:</small><pre>curl -X POST ${esc(API)}/ask \\\n  -H "Authorization: Bearer plv_…" \\\n  -H "Content-Type: application/json" \\\n  -d '{"message": "Add a payments service and connect it to orders"}'</pre></div>`,'CONNECTIONS')}
  /**
   * Input: provider (string), key (string: the one that was saved)
   * Output: Promise<void>
   * Processing: After a key was saved: load the providers again and, if the connections dialog still has that row, say "Connected" there and empty its box. The other rows keep what was typed, and a dialog closed or changed meanwhile stays as it is.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function keySaved(provider,key){toast(`${providerLabel(provider)} connected.`);await loadProviders();const box=$(`#key-${provider}`),says=box?.closest('.provider-row').querySelector('small');if(!box)return;if(box.value.trim()===key)box.value='';box.placeholder='Replace key';says.className='ok-text';says.textContent='Connected'}
  /**
   * Input: text (string)
   * Output: void
   * Processing: Keep the task of the AI run dialog for when it is opened again, with the prompt it goes with: a prompt changed since is the newer task.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function keepTask(text){state.runTask={text,prompt:$('#prompt-input').value}}
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: The AI run dialog: pick Claude, DeepSeek or OpenAI, the access, and the task: the one kept from the last visit while the prompt is still the same, else what the prompt says.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function showRunDialog(){await loadProviders();const chosen=$('#provider-select')?.value||'anthropic',prompt=$('#prompt-input').value,left=state.runTask,task=left?.text&&left.prompt===prompt?left.text:prompt.trim();state.runTask=null;openModal('Let an AI build on the whiteboard',`<label class="settings-control">Provider<select id="run-provider">${providerList.filter(p=>!p.own).map(p=>`<option value="${esc(p.provider)}" ${p.provider===chosen?'selected':''}>${esc(p.label)} · ${esc(p.model)}${p.configured?'':' (no key — add one first)'}</option>`).join('')}</select></label>${agentNames().length?`<label class="settings-control">Agent<select id="run-agent">${agentNames().map(n=>`<option value="${esc(n)}">${esc(n)}</option>`).join('')}</select></label>`:'<div class="row">You need an agent for this, and there are none yet. Add one now; your task is kept for when you come back.</div>'}<label class="settings-control">Access<select id="run-access"><option value="read-write">Read and write the whole project</option><option value="read">Read only</option><option value="existing">Keep the agent's current access</option></select></label><label class="settings-control">Task<textarea id="run-task" rows="4" placeholder="Add a payments service with a POST /charge endpoint and connect it to orders">${esc(task)}</textarea></label><div class="modal-actions"><button class="secondary" data-action="connections">API keys…</button><button class="secondary" data-action="close-modal">Cancel</button>${agentNames().length?'<button data-action="ai-run-start">Start</button>':'<button data-action="agent-new">Add an agent…</button>'}</div>`,'AI AGENT')}
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Start the AI run from the dialog and switch to the activity feed. Start works once until the server answers, so a double-click never starts two runs. A task with an API key in it is not sent: the key (the first of several) goes to the secure box, and the task without any key waits for the dialog to be opened again.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function startRun(){const task=$('#run-task').value.trim();if(!task){toast('Describe the task first.',true);return}const provider=$('#run-provider').value,agent=$('#run-agent')?.value;if(!agent){toast('Add an agent first.',true);return}let rest=task;for(let secret;secret=window.PlovaneSecretBox?.keyIn(rest);)rest=rest.replace(secret,'').trim();if(rest!==task){keepTask(rest);$('#modal').close();window.PlovaneSecretBox.takeKey(task);return}if(startRun.sending)return;startRun.sending=true;const button=$('[data-action="ai-run-start"]');if(button)button.disabled=true;try{const run=await request('agent/run',{method:'POST',body:JSON.stringify({prompt:task,provider,agent,access:$('#run-access').value})});runs[run.id]={id:run.id,agent:run.agent,provider:run.provider,status:'running',steps:0,prompt:run.prompt};$('#modal').close();$('#prompt-input').value='';setTab('activity');toast(`${run.agent} is working with ${providerLabel(run.provider)}.`)}catch(e){toast(e.message,true)}finally{startRun.sending=false;if(button)button.disabled=false}}
  /**
   * Input: agent (string)
   * Output: void
   * Processing: The access dialog for one agent: folder path and mode.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function showGrant(agent){const a=(state.data.board.agents||{})[agent]||{};openModal(`Access for ${agent}`,`<p class="muted">Current: ${esc(grantsText(a))}. The most specific folder wins, so "none" on a subfolder blocks it.</p><label class="settings-control">Folder<input id="grant-path" value="." autocomplete="off"></label><label class="settings-control">Access<select id="grant-mode"><option value="read-write">Read and write</option><option value="read">Read only</option><option value="none">No access</option></select></label><div class="modal-actions"><button class="secondary" data-action="close-modal">Cancel</button><button data-action="agent-grant-apply" data-agent="${esc(agent)}">Apply</button></div>`,'AGENT ACCESS')}
  /**
   * Input: text (string)
   * Output: string
   * Processing: The text with a capital first letter.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function sentenceCase(text){return text.charAt(0).toUpperCase()+text.slice(1)}
  /**
   * Input: path (string)
   * Output: string
   * Processing: Quote the path of a new file or folder. One that starts with a dash is written from this folder (./--name), so it is not read as an option.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function pathArg(path){const at=path.trim();return quoteArg(at.startsWith('-')?`./${at}`:path)}
  /**
   * Input: value (string)
   * Output: string
   * Processing: Quote a slash-command argument that has spaces, quotes or backslashes.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function quoteArg(value){return /^[\w./:-]+$/.test(value)?value:`"${value.replace(/[\\"]/g,'\\$&')}"`}
  /**
   * Input: agent (string)
   * Output: Promise<void>
   * Processing: Issue an API key for an agent and show how to connect an AI with it.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  async function connectAgent(agent){try{const data=await request(`agents/${encodeURIComponent(agent)}/token`,{method:'POST',body:'{}'});openModal(`Connect ${agent}`,`<p>This key is shown once. Anything using it acts as <b>${esc(agent)}</b>, limited to: ${esc(grantsText({grants:data.grants}))}.</p><pre class="token-box">${esc(data.token)}</pre><button data-action="copy-token" data-token="${esc(data.token)}">Copy key</button><div class="row"><b>HTTP API</b><pre>curl -X POST ${esc(API)}/ask \\\n  -H "Authorization: Bearer ${esc(data.token)}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"message": "Add a payments service and connect it to orders"}'</pre><small>Plovane\'s AI makes the change on the whiteboard; agents cannot edit it directly.</small></div>`,'AGENT KEY');render()}catch(e){toast(e.message,true)}}
  /**
   * Input: id (string)
   * Output: Promise<void>
   * Processing: Show a block's real source code from the project.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  async function showCode(id){const b=state.data.board.blocks[id];if(!b)return;const target=b.path||b.meta?.file||id;try{const data=await request('command',{method:'POST',body:JSON.stringify({command:`/open ${quoteArg(target)}`})});const r=data.result||{};openModal(b.name||target,r.content!==undefined?`<div class="row muted">${esc(r.path)}${r.line?` · line ${r.line}`:''}</div><pre class="code-view">${esc(r.content)}</pre>`:`<div class="row">${esc(r.path)}</div><pre>${esc((r.files||[]).join('\n'))}</pre>`,'SOURCE')}catch(e){toast(e.message,true)}}
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Show the project's real Git status.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function showGit(){try{const data=await request('command',{method:'POST',body:JSON.stringify({command:'/git status'})});openModal('Git',`<p>Git is the source of truth for the code; the whiteboard maps onto it.</p>${resultHTML(data.result||{})}<div class="modal-actions"><button class="secondary" data-action="close-modal">Close</button><button data-command="/git sync">Sync (pull and push)</button></div>`,'PROJECT')}catch(e){toast(e.message,true)}}
  /**
   * Input: none
   * Output: void
   * Processing: Pick project files to mention in the prompt as context.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function showAttach(){const files=Object.values(state.data?.board?.blocks||{}).filter(b=>b.kind==='file'&&b.path);openModal('Add context',files.length?`<p class="muted">Pick files to mention in your prompt.</p>${files.map(f=>`<button class="attach-row" data-action="attach-path" data-path="${esc(f.path)}">▧ ${esc(f.path)}</button>`).join('')}`:'<p>No files on the board yet. Import the project first (File › Import project).</p>','PROMPT CONTEXT')}
  /**
   * Input: none
   * Output: string[]
   * Processing: Names of the agents on the board (added in the Plovane CLI).
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function agentNames(){return Object.keys(state.data?.board?.agents||{}).sort()}
  /**
   * Input: text (string)
   * Output: void
   * Processing: Open the Plovane CLI panel and prefill its input, closing any dialog.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function openCli(text){if($('#modal').open)$('#modal').close();if(!layout.bottomOpen){layout.bottomOpen=true;applyLayout()}const panel=$('#cli-panel'),frame=$('#cli-panel iframe');if(!panel.classList.contains('open'))menuClick('toggle-cli');const send=()=>frame.contentWindow?.postMessage({type:'plovane-cli-focus',text},location.origin);if(frame.contentDocument?.readyState==='complete')send();else frame.addEventListener('load',send,{once:true});setTimeout(send,400)}
  /**
   * Input: node (HTMLElement)
   * Output: boolean
   * Processing: Handle the agent, AI and connection buttons; true when handled.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  // Whiteboards (#72): each is a .plo file (JSON full of commands) in its own tab; download, open, create.
  async function saveBoardFile(){try{const data=await request('board/file');const blob=new Blob([JSON.stringify(data.file,null,1)+'\n'],{type:'application/json'});const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download=data.name;document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(link.href),1000);toast(`Saved ${data.file.commands.length} commands to ${data.name}.`)}catch(e){toast(e.message,true)}}
  function boardLabel(file){return file===MAIN_BOARD?'Whiteboard':file===FILE_EXPLORER?'▤ File explorer':file.replace(/\.plo$/,'').split('/').pop()}
  function renderTabs(){const box=$('#board-tabs');if(!box)return;const fixed=[MAIN_BOARD,...(tabs.all.includes(FILE_EXPLORER)?[FILE_EXPLORER]:[])],others=tabs.all.filter(f=>!fixed.includes(f)),shared=others.filter(f=>f.startsWith(SHARED_PREFIX)),own=others.filter(f=>!f.startsWith(SHARED_PREFIX));
    const shown=tabs.expanded?[...fixed,...others]:[...fixed,...(fixed.includes(tabs.active)?[]:[tabs.active])];
    box.innerHTML=shown.map(f=>`<span class="board-tab ${f===tabs.active?'active':''} ${f===MAIN_BOARD?'main':''} ${f===FILE_EXPLORER?'explorer':''}" role="tab" aria-selected="${f===tabs.active}"><button data-action="board-tab" data-board="${esc(f)}" title="${esc(f)}">${esc(boardLabel(f))}</button></span>`).join('')
      +(tabs.expanded?(others.length?'<button class="board-tab-arrow open" data-action="board-arrow" aria-expanded="true" title="Hide the other whiteboards" aria-label="Hide the other whiteboards">‹</button>':'')
        :(own.length?`<button class="board-tab-arrow" data-action="board-arrow" aria-expanded="false" title="Show the other whiteboards (${own.length})" aria-label="Show the other whiteboards">›<span>${own.length}</span></button>`:'')
        +(shared.length?`<button class="board-tab-arrow shared-chip" data-action="board-arrow" aria-expanded="false" title="Show the shared whiteboards you joined (${shared.length})" aria-label="Show the shared whiteboards (${shared.length})">Shared (${shared.length})</button>`:''))
      +(tabs.expanded?'<button class="board-tab-add" data-action="board-open" title="Open or create a whiteboard" aria-label="Open or create a whiteboard">+</button>':'')}
  async function loadBoards(){try{tabs.all=(await request('boards')).boards||[MAIN_BOARD]}catch(_){}if(!tabs.all.includes(tabs.active)){tabs.active=MAIN_BOARD;rememberTab();forgetGroups()}renderTabs()}
  async function toggleBoards(){tabs.expanded=!tabs.expanded;if(tabs.expanded)await loadBoards();else renderTabs()}
  /**
   * Input: none
   * Output: void
   * Processing: Close the API diagram, so the board or whiteboard just chosen is not hidden behind it.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function closeDiagram(){window.PlovaneOpen?.apis?.(false)}
  /**
   * Input: file (string)
   * Output: Promise<void>
   * Processing: Show a whiteboard file from its top level, also when a sub-whiteboard of it is open; stay on the old one when it cannot be loaded.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function switchPlo(file){if(!file)return;closeDiagram();endBlend();if($('#modal').open)$('#modal').close();if(!tabs.all.includes(file))tabs.all.push(file);hidePopup();const before=tabs.active;if(file!==MAIN_BOARD)tabs.expanded=true;if(file!==before)forgetGroups();tabs.active=file;renderTabs();if(!await refresh()){if(tabs.active===file){tabs.active=before;forgetGroups();renderTabs()}return}if(tabs.active!==file)return;rememberTab();boards.active='main';delete boards.views.main;saveBoards();nest.stack=[];nest.code={};state.selected=null;render();fit()}
  function rememberTab(){try{localStorage.setItem(ACTIVE_TAB_KEY,tabs.active)}catch(_){}}
  async function openBoardMenu(){let known=[];try{known=(await request('boards')).boards||[]}catch(e){toast(e.message,true);return}tabs.all=known;const rows=known.map(f=>`<button class="board-pick ${f===tabs.active?'open':''}" data-action="board-tab" data-board="${esc(f)}"><b>${esc(boardLabel(f))}</b><small>${esc(f)}${f===MAIN_BOARD?' · main':''}${f===tabs.active?' · showing':''}</small></button>`).join('');openModal('Open a whiteboard',`<p>Each whiteboard is a .plo file in the project. The main one, whiteboard.plo, opens first; the arrow beside it shows the others. They share the project's code and agents.</p><div class="board-picks">${rows}</div><div class="modal-actions"><button class="secondary" data-action="board-import">Import a .plo file…</button><button data-action="board-new">New whiteboard…</button></div>`,'WHITEBOARDS')}
  /**
   * Input: fromMission (boolean)
   * Output: Promise<void>
   * Processing: Ask for a name, create that whiteboard and open it; a refused name stays in the dialog with the reason. A name that starts with "--" is sent as the operation, since a command reads it as an option (see sendCommand).
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function newBoard(fromMission=false){let made='';await askText('New whiteboard',{undo:false,label:'Name (saved as NAME.plo in the project)',value:'designs/new',ok:'Create',run:async name=>{const dashes=name.startsWith('--'),data=await request(dashes?'op':'command',{method:'POST',body:JSON.stringify(dashes?{op:'board.new',args:{path:name}}:{command:`/board new ${JSON.stringify(name)}`})});made=data.result.board;return ''}});if(!made)return;try{if(fromMission)closeMissionControl();await switchPlo(made);toast(`Created ${made}.`)}catch(e){toast(e.message,true)}}
  function importBoardFile(){const input=document.createElement('input');input.type='file';input.accept='.plo,.json';input.onchange=async()=>{const file=input.files[0];if(!file)return;try{const content=await file.text();let made='';await askText('Import a whiteboard',{label:'Save it in the project as',value:file.name.replace(/\.(plo|json)$/,''),ok:'Import',run:async name=>{made=(await request('op',{method:'POST',body:JSON.stringify({op:'board.new',args:{path:name,content}})})).result.board;return ''}});if(!made)return;await switchPlo(made);toast(`Opened ${file.name} as ${made}.`)}catch(e){toast(e.message,true)}};input.click()}
  /**
   * Input: node (HTMLElement)
   * Output: boolean
   * Processing: Handle the agent, AI, connection, scan and template-pick buttons; true when handled. Security scan runs /security scan, whose weak spots show as badges; picking a template starts /template apply in the prompt. What writes in the prompt box opens a hidden bottom bar first.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function extraAction(node){const a=node.dataset.action,d=node.dataset;if(!a)return false;
    if(a==='library'&&window.PlovaneLibrary){window.PlovaneLibrary.open();return true}
    if(a==='use-template'){$('#modal').close();if(!layout.bottomOpen){layout.bottomOpen=true;applyLayout()}const input=$('#prompt-input');input.value=`/template apply ${quoteArg(d.template)} --name `;resizePrompt();input.focus();input.setSelectionRange(input.value.length,input.value.length);autocomplete();return true}
    if(a==='board-save'){saveBoardFile();return true}
    if(a==='board-open'){openBoardMenu();return true}
    if(a==='board-new'){newBoard();return true}
    if(a==='board-import'){importBoardFile();return true}
    if(a==='board-tab'){switchPlo(d.board);return true}
    if(a==='board-arrow'){toggleBoards();return true}
    if(a==='agent-access'){if(!layout.sideOpen){layout.sideOpen=true;applyLayout()}setTab('agents');return true}
    if(a==='ai-run'){showRunDialog();return true}
    if(a==='ai-run-start'){startRun();return true}
    if(a==='toolbar-more'){const extra=$('#toolbar-extra'),open=extra.hidden;extra.hidden=!open;node.setAttribute('aria-expanded',String(open));node.innerHTML=`${open?'View less':'View more'} <span aria-hidden="true">${open?'▴':'▾'}</span>`;return true}
    if(a==='connections'){if($('#modal').open&&$('#run-task'))keepTask($('#run-task').value.trim());showConnections();return true}  // from the AI run dialog: the task is kept for when it is opened again
    if(a==='account'){showConnections();return true}
    if(a==='stop-run'){request(`agent/runs/${d.run}/stop`,{method:'POST',body:'{}'}).then(()=>toast('Stopping after the current step.')).catch(e=>toast(e.message,true));return true}
    if(a==='agent-new'){if($('#modal').open){keepTask($('#run-task')?.value.trim()||'');$('#modal').close()}if(window.PlovaneStudio)window.PlovaneStudio.newAgent();else{openCli('/agent add ');toast('Agents are added in the Plovane CLI: type a name and press Enter.')}return true}
    if(a==='reconnect'){reconnect();return true}
    if(a==='agent-grant'){if(window.PlovaneStudio)window.PlovaneStudio.permissions(d.agent);else showGrant(d.agent);return true}
    if(a==='agent-grant-apply'){const path=$('#grant-path').value.trim()||'.',mode=$('#grant-mode').value;$('#modal').close();runCommand(`/agent grant ${quoteArg(d.agent)} ${quoteArg(path)} --mode ${mode}`,true);return true}
    if(a==='agent-connect'){once(`key ${d.agent}`,()=>connectAgent(d.agent),()=>$$('[data-action="agent-connect"]').filter(b=>b.dataset.agent===d.agent));return true}
    if(a==='agent-revoke'){if(confirm(`Revoke ${d.agent}'s API key? Anything using it stops working.`))request(`agents/${encodeURIComponent(d.agent)}/token`,{method:'DELETE'}).then(()=>toast(`${d.agent}'s key revoked.`)).catch(e=>toast(e.message,true));return true}
    if(a==='copy-token'){navigator.clipboard?.writeText(d.token).then(()=>toast('Key copied.'),()=>toast('Copy failed; select the key and copy it.',true));return true}
    if(a==='save-key'){const input=$(`#key-${d.provider}`),key=input?.value.trim();if(!key){toast('Paste a key first.',true);return true}once(`key ${d.provider}`,()=>request(`providers/${d.provider}/key`,{method:'POST',body:JSON.stringify({key})}).then(()=>keySaved(d.provider,key)).catch(e=>toast(e.message,true)),()=>$$('[data-action="save-key"]').filter(b=>b.dataset.provider===d.provider));return true}
    if(a==='attach-path'){if(!layout.bottomOpen){layout.bottomOpen=true;applyLayout()}const input=$('#prompt-input');input.value=`${input.value.trim()} @${d.path}`.trim()+' ';$('#modal').close();input.focus();resizePrompt();return true}
    if(a==='open-code'&&d.block){showCode(d.block);return true}
    if(a==='scan'){const b=state.selected&&state.data?.board?.blocks?.[state.selected],path=b&&(b.path||b.meta?.file);runCommand(path?`/security scan ${quoteArg(path)}`:'/security scan');return true}  // weak spots show as ⚠ badges on the files
    if(a==='use-entry'){if($('#modal').open)$('#modal').close();if(!layout.bottomOpen){layout.bottomOpen=true;applyLayout()}const input=$('#prompt-input');input.value=`/insert ${d.entry} --into `;document.getElementById('rv-quiet')?.setAttribute('hidden','');input.focus();return true}
    if(a==='find-code'){askText('Find verified code',{label:'What code do you need?',value:$('#prompt-input').value.trim(),placeholder:'retry a failed request',ok:'Search',leavable:true,run:q=>commandProblem(`/rank ${quoteArg(q)} --k 5`,{op:'library.rank',args:{query:q,k:5}})});return true}
    if(a==='connect-to'){$('#modal').close();runCommand(connectLine(d.from,d.to));return true}
    if(a==='zoom-into'){hidePopup();flyInto(d.block||state.selected);return true}
    if(a==='zoom-up'){if(nest.stack.length>1&&blendOK()){flyBack(nest.stack.length-2);return true}if(leave())fit(true);return true}
    if(a==='crumb'){closeDiagram();flyBack(Number(d.crumb));return true}
    if(a==='switch-board'){closeDiagram();switchBoard(d.board);return true}
    if(a==='make-subboard'){const b=actionBlock();if(!b||b.kind!=='folder'){toast('Zoom into a folder first.',true);return true}const sub=createSubBoard(b);toast(`Made "${sub.name}" into a sub-whiteboard.`);switchBoard(sub.id);return true}
    if(a==='open-subboard'){switchBoard(d.board);return true}
    if(a==='mission-control'){openMissionControl();return true}
    if(a==='mission-close'){closeMissionControl();return true}
    if(a==='mission-new-board'){newBoard(true);return true}
    if(a==='mission-pick'){openBoardCard(d.plo,d.board);return true}
    if(a==='mission-delete'){if(confirm(`Delete sub-whiteboard "${(boards.list.find(b=>b.id===d.board)||{}).name||d.board}"? Its own content is removed; the folder remains.`)){deleteSubBoard(d.board);renderCrumbs();renderMissionControl()}return true}
    if(a==='generate-blocks'){hidePopup();generateBlocks(actionBlock());return true}
    if(a==='split-functions'){splitFunctions(actionBlock());return true}
    if(a==='edit-code'){hidePopup();editCode(actionBlock());return true}
    if(a==='focus-info'){const top=nest.stack[nest.stack.length-1];if(top?.id)openBlock(top.id);return true}
    if(a==='editor-save'){saveCode();return true}
    if(a==='editor-close'){closeEditor();return true}
    if(a==='editor-reload'){reloadEditor();return true}
    if(a==='service-new'){askText('New service',{label:'Name',value:'new-service',ok:'Add',run:name=>commandProblem(`/block add service ${quoteArg(name)}`,{op:'block.add',args:{kind:'service',name}})});return true}
    return false}
  $('#provider-select')?.addEventListener('change',e=>localStorage.setItem('plovane-provider',e.target.value));
  /**
   * Input: none
   * Output: void
   * Processing: Hide the floating actions over a selected block.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function hidePopup(){$('#selection-popup').classList.toggle('show',false)}
  /**
   * Input: blocks (object), root (string|null)
   * Output: object[]
   * Processing: The blocks at the top of a whiteboard, or directly inside one folder of it.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function previewBlocks(blocks,root){return Object.values(blocks||{}).filter(b=>!HIDDEN.has(b.kind)&&(root?b.parent===root:!b.parent||!blocks[b.parent]))}
  /**
   * Input: none
   * Output: void
   * Processing: Draw a card for every whiteboard: each .plo file in the project, then the folder sub-whiteboards kept in this browser whose folder still exists.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function renderMissionControl(){const host=$('#mc-grid');if(!host)return;const W=300,H=180,pad=12,held=host.contains(document.activeElement)?document.activeElement.dataset.key:null;mission.blocks[tabs.active]=boardBlocks();
    const cards=[...tabs.all.map(file=>({plo:file,id:'main',name:boardLabel(file).replace(/^▤ /,''),root:null,note:file})),...boards.list.filter(b=>b.root).map(b=>({plo:b.plo||(boardBlocks()[b.root]?tabs.active:FILE_EXPLORER),id:b.id,name:b.name,root:b.root,note:'Folder sub-whiteboard'})).filter(c=>c.plo===tabs.active?rootOf(c):!mission.blocks[c.plo]||mission.blocks[c.plo][c.root])];
    host.innerHTML=cards.map(c=>{const blocks=mission.blocks[c.plo],kids=blocks?previewBlocks(blocks,c.root):[],shown=kids.slice(0,12),cells=shown.length?grid(shown.length,{x:pad,y:pad,w:W-2*pad,h:H-2*pad}):[],active=c.plo===tabs.active&&c.id===boards.active;
      const tiles=shown.map((k,i)=>{const r=cells[i];return `<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" rx="4" class="mc-rect ${esc(k.kind||'block')}"></rect><text x="${r.x+r.w/2}" y="${r.y+r.h/2+3}" text-anchor="middle" class="mc-label">${esc((k.name||k.id||'').slice(0,14))}</text>`}).join('');
      return `<article class="mc-card ${active?'active':''}" data-action="mission-pick" data-key="${esc(c.plo+'|'+c.id)}" data-plo="${esc(c.plo)}" data-board="${esc(c.id)}" tabindex="0" role="button" aria-label="Open ${esc(c.name)}"><div class="mc-preview"><svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet">${shown.length?tiles:`<text x="${W/2}" y="${H/2}" text-anchor="middle" class="mc-empty">${blocks?'Empty':'Click to open'}</text>`}</svg></div><footer><div><b>▦ ${esc(c.name)}</b>${active?'<span class="mc-badge">Active</span>':''}</div><small>${esc(c.note)}${blocks?` · ${kids.length} block${kids.length===1?'':'s'}`:''}</small></footer>${c.root?`<button class="mc-del" data-action="mission-delete" data-board="${esc(c.id)}" aria-label="Delete ${esc(c.name)}">×</button>`:''}</article>`}).join('');
    if(held)$$('.mc-card',host).find(n=>n.dataset.key===held)?.focus()}
  const mission={blocks:{}};
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Show every whiteboard, then fill in previews for the ones that are not open.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  async function openMissionControl(){const mc=$('#mission-control');mission.blocks={};renderMissionControl();mc.hidden=false;mc.setAttribute('aria-hidden','false');document.body.classList.add('mission-open');($('.mc-card.active',mc)||$('.mc-card',mc))?.focus();
    await loadBoards();if(mc.hidden)return;renderMissionControl();
    for(const file of tabs.all.filter(x=>x!==tabs.active).slice(0,8)){try{const data=await request('board',{headers:{'X-Plovane-Board':file}});mission.blocks[file]=(data.board||data).blocks||{}}catch(_){continue}if(mc.hidden)return;renderMissionControl()}}
  /**
   * Input: plo (string), id (string)
   * Output: Promise<void>
   * Processing: Open the whiteboard behind a card: its file first, then the folder sub-whiteboard in it. The API diagram closes even when that board is the one already open.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function openBoardCard(plo,id){closeMissionControl();closeDiagram();if(plo&&plo!==tabs.active){await switchPlo(plo);if(tabs.active!==plo)return}if(id!==boards.active)switchBoard(id)}
  $('#mission-control').addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&!e.ctrlKey&&e.target.classList.contains('mc-card')){e.preventDefault();e.target.click()}});
  function closeMissionControl(){const mc=$('#mission-control');mc.hidden=true;mc.setAttribute('aria-hidden','true');document.body.classList.remove('mission-open')}
  $('#mission-control').addEventListener('click',e=>{if(!e.target.closest('.mc-card,[data-action]'))closeMissionControl()})  // its buttons decide for themselves: cancelling + New Whiteboard comes back here
  /**
   * Input: none
   * Output: Promise<boolean> (true: the boards changed, redraw)
   * Processing: Put the project's real folders and files on an empty board, once per project; an empty folder gets first-step help instead.
   *   The loading card says "Reading your project's files…" only once the sync has taken 700 ms, then "Laying out N
   *   files…" (N from the reply) while the board is fetched and drawn; a reply with result.unchanged (no file changed)
   *   draws nothing new: no loading card, no reload of the board list, false.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  // The main whiteboard starts empty: it shows what you and your AI build. The project's folders and files live on the
  // File explorer whiteboard, which the server fills from disk and keeps in step (POST explorer starts that, once).
  async function autoImport(){if(autoImport.started)return false;autoImport.started=true;const slow=setTimeout(()=>boardLoading('Reading your project’s files…'),700);try{const data=await request('explorer',{method:'POST',quiet:true});clearTimeout(slow);if(data?.result?.unchanged){autoImport.failures=0;return false}
    const found=+data?.files_found||0;if(found)boardLoading(`Laying out ${found.toLocaleString()} file${found===1?'':'s'}…`);  // the sync's reply counts the files; drawing them is the wait left
    await loadBoards();if(autoImport.retry){clearTimeout(autoImport.retry);autoImport.retry=null}autoImport.failures=0;return true}catch(_){clearTimeout(slow);autoImport.started=false;autoImport.failures=(autoImport.failures||0)+1;if(!autoImport.retry)autoImport.retry=setTimeout(async()=>{autoImport.retry=null;if(await autoImport())await refresh()},Math.min(30000,2000*2**Math.min(autoImport.failures-1,4)));return false}}
  const editorArea=$('#code-editor textarea');editorArea.addEventListener('input',syncGutter);editorArea.addEventListener('scroll',syncGutter);editorArea.addEventListener('keydown',e=>{if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='s'){e.preventDefault();saveCode()}else if(e.key==='Escape'){e.preventDefault();closeEditor()}else if(e.key==='Tab'&&!editorArea.readOnly){e.preventDefault();PlovaneEditing.tabKey(editorArea,PlovaneEditing.indentUnit($('#code-editor').dataset.path,editorArea.value),e.shiftKey)}e.stopPropagation()});
  // Used by code-view.js (file panel, quick open) and agent-chat.js (chat with an agent).
  window.PlovaneWhiteboard={sentenceCase,pathArg,closeTop:()=>!$('dialog[open]')&&closeTop(),renewToken:()=>once('new token',renewToken),closeMenus,request,refresh,runCommand,commandProblem,nameBatch,rebuildSteps,askText,askConfirm,once,layerOpen,loadProviders,showConnections,pinMark,get planning(){return state.planning},get live(){return !!state.live},get providers(){return providerList},plan:planPrompt,applyPlan:applyPromptPlan,render,position,toast,flyTo,quoteArg,openModal,blocks:()=>boardBlocks(),realBlock,get items(){return nest.items},get spacePan(){return preferences.panMode==='space'&&spacePressed},codeText:path=>nest.code[path]?.text,get plo(){return tabs.active},switchBoard:file=>switchPlo(file),FILE_EXPLORER,MAIN_BOARD,get focus(){return focusEntry().id||null},get board(){return state.data},get commands(){return state.commands},get view(){return{scale:state.scale,x:state.x,y:state.y}},room:()=>roomOf(),refit(){if(!state.data)return;render();if(state.fitted)fit(false)},setView(x,y,scale){state.fitted=false;state.x=x;state.y=y;state.scale=scale;applyTransform()}};
  if(!window.plovaneDesktop?.goHome)$('[data-action="home"]')?.setAttribute('hidden','');  // the home page exists only in the desktop app
})();
