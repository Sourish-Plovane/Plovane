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
  const TOKEN = document.querySelector('meta[name="plovane-token"]')?.content || window.PLOVANE_TOKEN || '';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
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
  const state = { data:null, commands:[], scale:.86, x:170, y:105, selected:null, tab:'files', online:false, lastPrompt:'', log:[], viewLevel:1, demo:false, drag:null, planning:false, runTask:'' };
  const layout = { sideWidth:240, bottomHeight:190, overlap:0, sideOpen:false, bottomOpen:true, ...store('plovane-whiteboard-layout',{}), sideOpen:false };
  // The prompt panel needs room for its header, the box and its footer; older builds let a drag shut it
  // with no visible way back, so layouts saved before version 2 open it again once.
  const PROMPT_MIN=150;layout.bottomHeight=Math.max(PROMPT_MIN,layout.bottomHeight||190);layout.bottomOpen=true;layout.version=3  // the prompt is how you use Plovane: it always opens with the page
  const preferences = { gridVisible:true, gridSpacing:20, gridContrast:1, zoomSensitivity:1, panMode:'drag', codeFontSize:12, codeTheme:'auto', ...store('plovane-whiteboard-preferences',{}) };
  // The grid shows by default. A build briefly turned it off; settings saved then get it back once (Settings › Show grid).
  if(preferences.gridVersion===2){preferences.gridVisible=true;delete preferences.gridVersion}
  let spacePressed=false;
  // Live activity feed, AI runs by id, blocks to highlight after the next redraw, providers with keys.
  const activity=[];const runs={};let flashIds=new Set(),refreshTimer=null,providerList=[];
  const kinds = {agent:'🤖',service:'⚙️',server:'🖥️',external:'🌐',database:'🗄️',queue:'📬',endpoint:'🔌',folder:'📁',group:'🗂️',file:'📄',function:'🔧',class:'🧩',step:'👣',code:'💻',scan:'🔍',note:'📝',slot:'⬜'};
  const LANG_ICONS = {python:['Py','#9CC8FF'],javascript:['JS','#FFF07A'],typescript:['TS','#8EC5FF'],css:['#','#D3BCFF'],html:['<>','#FFB899'],markdown:['¶','#E4E4EA'],json:['{}','#B8F2C8'],cpp:['C+','#A9C7FF'],shell:['$','#C8F5A0']};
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
   *   next, never raw errors, with the server's error code on error.code.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function request(path, options={}){
    const label=busyLabel(path,options),timer=label&&setTimeout(()=>busy(label,1),400);
    let response;try{response=await fetch(`${API}/${path}`,{...options,headers:{'Content-Type':'application/json','X-Plovane-Board':tabs.active,...(TOKEN?{Authorization:`Bearer ${TOKEN}`}:{}),...(options.headers||{})}})}catch(_){throw new Error("Can't reach the whiteboard server. Is it still running? Start it again with: plovane open")}
    finally{if(timer){clearTimeout(timer);busy(label,-1)}}
    let envelope=null;try{envelope=await response.json()}catch(_){}
    if(!envelope)throw new Error(`The whiteboard server hit an unexpected problem (HTTP ${response.status}). Nothing was changed. Try again; if it keeps happening, look at the terminal running Plovane.`);
    if(!response.ok||!envelope.ok)throw Object.assign(new Error(friendlyError(envelope.error,response.status)),{code:envelope.error?.code||''});return envelope.data;
  }
  /**
   * Input: error (object|undefined), status (number)
   * Output: string
   * Processing: One readable sentence for an API error, with the next step for the common cases. A message that starts with a file path keeps the path's own capitals.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function friendlyError(error,status){const code=error?.code||'',message=String(error?.message||`Request failed (${status})`);
    if(code==='INTERNAL'){const what=(message.match(/^(\/[\w ]+?) failed/)||[])[1];return `${what?what+' ':'That '}hit a bug, so nothing was changed. Try again, or undo your last step; if it keeps happening, the details are in the terminal running Plovane.`}
    if(code==='LLM_UNAVAILABLE')return `${message.replace(/\.$/,'')}. The AI is optional: summaries and line-by-line English also work for free without it.`;
    const first=(message.match(/^\S+/)||[''])[0].replace(/[.,:;]+$/,'');return /[\\/._]/.test(first)?message:message.charAt(0).toUpperCase()+message.slice(1)}
  const busyNow=new Map();
  /**
   * Input: path (string), options (object)
   * Output: string|null
   * Processing: What a slow call is doing, in words, or null for calls that never need a busy pill (reads and background work).
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function busyLabel(path,options){if(options.quiet)return null;if(!options.method||options.method==='GET')return path.startsWith('library')?'Loading the code library…':null;let body={};try{body=JSON.parse(options.body||'{}')}catch(_){}
    const text=String(body.command||body.op||'');const words=[[/^\/project import|project\.import/,'Importing your project…'],[/--provider|ask|explain|ai /,'Asking the AI…'],[/^\/summary|code\.summary/,'Writing file summaries…'],[/^\/translate|code\.translate/,'Turning code into English…'],[/^\/board make/,'Building the whiteboard…'],[/^\/frontend start/,'Starting your app…'],[/^\/(security scan|endpoint scan)/,'Scanning the code…'],[/^\/(find|search|library)|library\./,'Searching the code library (the first search loads it, about 10 s)…'],[/^\/blocks|code\.blocks|generate/,'Breaking the code into blocks…']];
    for(const [re,label] of words)if(re.test(text))return label;return 'Working…'}
  /**
   * Input: label (string), delta (number)
   * Output: void
   * Processing: Show or hide the busy pill; several slow calls at once show the newest.
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  function busy(label,delta){busyNow.set(label,(busyNow.get(label)||0)+delta);if(busyNow.get(label)<=0)busyNow.delete(label);let pill=$('#busy');if(!pill){pill=document.createElement('div');pill.id='busy';pill.className='busy-pill';pill.setAttribute('role','status');document.body.append(pill)}
    const labels=[...busyNow.keys()];pill.hidden=!labels.length;if(labels.length)pill.innerHTML=`<span class="busy-spin" aria-hidden="true"></span>${esc(labels[labels.length-1])}`}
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
   * Processing: Show a short message for a few seconds.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function toast(text,error=false){const t=$('#toast');t.textContent=text;t.classList.toggle('error',error);raiseToast();t.classList.add('show');clearTimeout(toast.timer);toast.timer=setTimeout(()=>{t.classList.remove('show');toast.timer=setTimeout(()=>{try{t.hidePopover?.()}catch(_){}},220)},3200)}
  /**
   * Input: title (string), options ({label, value, placeholder, ok, allowEmpty, note (string | (text) => string), run ((text) => Promise<string>)})
   * Output: Promise<string|null>
   * Processing: Ask for one line of text in the page (the desktop app has no window.prompt); null when cancelled or empty.
   *   A note (text, or a function of what is typed) says what will happen. With run, OK runs it first: a problem it
   *   returns is shown in the dialog, which stays open with the typed text.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function askText(title,{label='',value='',placeholder='',ok='OK',allowEmpty=false,note='',run=null}={}){return new Promise(done=>{const box=document.createElement('dialog');let answer=null;box.className='modal ask-box';
    box.innerHTML=`<form><div class="modal-head"><h2>${esc(title)}</h2></div><div class="modal-body"><label class="settings-control">${esc(label)}<input value="${esc(value)}" placeholder="${esc(placeholder)}" aria-label="${esc(label||title)}" autocomplete="off" spellcheck="false"></label><p class="ask-note" hidden></p><p class="ask-error" role="alert" hidden></p><div class="modal-actions"><button type="button" class="secondary">Cancel</button><button type="submit">${esc(ok)}</button></div></div></form>`;
    const input=$('input',box),send=$('button[type=submit]',box),hint=$('.ask-note',box),problem=$('.ask-error',box);
    const showNote=()=>{const text=typeof note==='function'?note(input.value.trim()):note;hint.textContent=text||'';hint.hidden=!text};
    input.addEventListener('input',()=>{problem.hidden=true;showNote()});showNote();
    $('.secondary',box).onclick=()=>box.close();
    $('form',box).onsubmit=async e=>{e.preventDefault();if(send.disabled)return;const text=input.value.trim();if(!text&&!allowEmpty){input.focus();return}
      if(run){send.disabled=true;let why='';try{why=await run(text)}catch(error){why=error.message}send.disabled=false;if(!box.open){if(why)toast(why,true);return}if(why){problem.textContent=why;problem.hidden=false;input.focus();return}}
      answer=text;box.close()};
    box.addEventListener('close',()=>{box.remove();done(answer)});document.body.append(box);box.showModal();input.focus();input.select()})}
  /**
   * Input: title (string), message (string), options ({ok, cancel})
   * Output: Promise<boolean>
   * Processing: Ask a yes or no question in the page before something that loses work; false when cancelled or closed.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function askConfirm(title,message,{ok='Continue',cancel='Cancel'}={}){return new Promise(done=>{const box=document.createElement('dialog');let yes=false;box.className='modal ask-box';
    box.innerHTML=`<form><div class="modal-head"><h2>${esc(title)}</h2></div><div class="modal-body"><p>${esc(message)}</p><div class="modal-actions"><button type="button" class="secondary">${esc(cancel)}</button><button type="submit">${esc(ok)}</button></div></div></form>`;
    $('.secondary',box).onclick=()=>box.close();$('form',box).onsubmit=e=>{e.preventDefault();yes=true;box.close()};
    box.addEventListener('close',()=>{box.remove();done(yes)});document.body.append(box);box.showModal();$('.secondary',box).focus()})}
  /**
   * Input: target (Element)
   * Output: boolean
   * Processing: Whether the person is typing in a field, so single-key shortcuts and board undo must stay out of the way.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function isEditing(target){return !!target?.closest?.('input,textarea,select,[contenteditable="true"]')}
  /**
   * Input: none
   * Output: boolean
   * Processing: Whether a dialog, sheet, menu or popover is open above the board.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function layerOpen(){return $$('dialog[open],#mission-control,.studio-sheet,.lib-sheet,.quick-open,.ov-pop,.dc-menu,.connect-pick,.grant-pop,.sp-name,.menu-wrap.open').some(n=>!n.hidden&&n.getClientRects().length>0)}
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
    if(!preferences.gridVisible){layer.hidden=true;return}layer.hidden=false;const dark=document.body.dataset.theme==='dark',key=`${dark}|${preferences.gridSpacing}|${preferences.gridContrast}`;let k=state.scale/(gridPaint.anchor||state.scale);
    if(!gridPaint.anchor||k<.85||k>1.25||gridPaint.key!==key){const z=state.scale,base=Math.max(8,Math.min(48,preferences.gridSpacing*z)),major=base*5,fade=Math.max(.25,Math.min(1,preferences.gridContrast)),minorColor=dark?`rgba(120,128,145,${.34*fade})`:`rgba(140,148,162,${.28*fade})`,majorColor=dark?`rgba(95,103,120,${.34*fade})`:`rgba(160,168,182,${.28*fade})`;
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
  const KIND_ORDER={service:0,server:0,endpoint:1,database:1,queue:1,external:1,folder:2,slot:2,file:3,class:4,function:4,group:4,step:4,code:5,note:6};
  const nest={stack:[],items:new Map(),code:{},target:null,anim:0,anchor:null,hold:false,wheelAt:0};
  // Multi-whiteboard: the main board plus sub-whiteboards promoted from folders. Each remembers its
  // own zoom path and camera. Switching boards saves the current one's view and restores the next.
  const boards={list:[{id:'main',name:'Main whiteboard',root:null,parent:null,at:Date.now()}],active:'main',views:{}};let boardsKey='';
  /**
   * Input: none
   * Output: void
   * Processing: Remember the folder sub-whiteboards of the open project in this browser.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function saveBoards(){if(boardsKey)try{localStorage.setItem(boardsKey,JSON.stringify(boards))}catch(_){}}
  /**
   * Input: project (string)
   * Output: void
   * Processing: Load the project's own sub-whiteboards, once; a list saved before they were kept per project moves to the first project opened.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function useProject(project){const key=`plovane-boards:${project||''}`;if(!project||key===boardsKey)return;boardsKey=key;let saved=store(key,null);if(!saved){saved=store('plovane-boards',null);try{localStorage.removeItem('plovane-boards')}catch(_){}}
    const list=Array.isArray(saved?.list)?saved.list.filter(b=>b&&b.id):[];if(list.some(b=>b.id==='main'))boards.list=list;boards.views=saved?.views||{};const open=boards.list.find(b=>b.id===saved?.active);boards.active=open&&(!open.root||boardBlocks()[open.root])?open.id:'main';saveBoards()}
  function currentBoard(){return boards.list.find(b=>b.id===boards.active)||boards.list[0]}
  // The top of the open whiteboard tab: its folder sub-board's name on the main whiteboard, else the tab's own name.
  function rootTitle(){const b=currentBoard();return tabs.active===MAIN_BOARD?(b.parent?b.name:'Whiteboard'):boardLabel(tabs.active).replace(/^▤ /,'')}
  function subboardFor(folderId){return boards.list.find(b=>b.root===folderId)}
  function captureView(){return {stack:nest.stack.map(e=>({...e})),scale:state.scale,x:state.x,y:state.y}}
  function switchBoard(id,{animate=true}={}){if(!boards.list.find(b=>b.id===id))return;boards.views[boards.active]=captureView();boards.active=id;const target=currentBoard(),saved=boards.views[id],all=boardBlocks(),v=$('#canvas-viewport');state.selected=null;hidePopup();
    if(saved&&saved.stack&&saved.stack.length){nest.stack=saved.stack.map(e=>({...e}));state.scale=saved.scale;state.x=saved.x;state.y=saved.y;render()}
    else{const ratio=Math.max(.45,Math.min(1,(v.clientHeight||600)/(v.clientWidth||1000)));nest.stack=target.root&&all[target.root]?[{id:target.root,w:FRAME_W,h:FRAME_W*ratio}]:[];focusEntry();render();fit(animate)}
    saveBoards();fadeIn()}
  function createSubBoard(folderBlock){if(!folderBlock)return null;const found=subboardFor(folderBlock.id);if(found)return found;const id='wb-'+Math.random().toString(36).slice(2,8);const board={id,name:folderBlock.name||folderBlock.id,root:folderBlock.id,plo:tabs.active,parent:boards.active,at:Date.now()};boards.list.push(board);saveBoards();return board}
  function deleteSubBoard(id){const i=boards.list.findIndex(b=>b.id===id);if(i<1)return;boards.list.splice(i,1);delete boards.views[id];if(boards.active===id)boards.active='main';saveBoards()}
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
  function boardBlocks(){return (state.data?.board||state.data||{}).blocks||{}}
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
   * Processing: The blocks drawn inside a block (or at the top of the project), AI outline first.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function childrenOf(id){const all=boardBlocks();let list=Object.values(all).filter(b=>!HIDDEN.has(b.kind)&&(id==null?(!b.parent||!all[b.parent]):b.parent===id));
    if(list.some(b=>b.meta?.source==='ai'))list=list.filter(b=>b.meta?.source==='ai'||!['function','class','step'].includes(b.kind));
    return list.sort((a,b)=>(KIND_ORDER[a.kind]??7)-(KIND_ORDER[b.kind]??7)||lineOf(a)-lineOf(b)||String(a.name).localeCompare(String(b.name)))}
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
   * Input: inner (object)
   * Output: object
   * Processing: Font, line height and padding for code shown in a box, proportional to its width.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function codeMetrics(inner,n=0){const pad=inner.w*.03,fill=n?(inner.h-2*pad)/(n*1.55):0,font=Math.max(inner.w/95,Math.min(inner.w/42,fill||inner.w/95)),line=font*1.55;return {font,line,pad}}
  /**
   * Input: source (object)
   * Output: string[] | null
   * Processing: The lines a block covers, once its file has been fetched (fetching it the first time).
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function codeLines(source){if(!source)return null;if(source.inline!=null)return String(source.inline).split('\n');const entry=nest.code[source.path];
    if(!entry){nest.code[source.path]={loading:true};request('command',{method:'POST',body:JSON.stringify({command:`/open ${quoteArg(source.path)}`})}).then(d=>{nest.code[source.path]={text:d.result?.content??''};render()}).catch(e=>{nest.code[source.path]={error:e.message};render()});return null}
    if(entry.error)return ['// '+entry.error];if(entry.text==null)return null;const all=entry.text.split('\n');return all.slice(source.from-1,Math.min(all.length,source.to))}
  const KW=new Set('def class return if elif else for while try except finally with as import from raise yield lambda pass break continue and or not in is None True False async await function const let var new this export default switch case throw catch typeof interface type extends implements public private static void null undefined true false self'.split(' '));
  /**
   * Input: line (string), state ({python (boolean), quote (string)}, changed as lines are read)
   * Output: string
   * Processing: One line of code as escaped HTML with keywords, strings, numbers and comments coloured. The state carries an
   *   open Python docstring from one line to the next.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function highlight(line,state={}){const token=/(#.*$|\/\/.*$)|("""|''')|("(?:[^"\\]|\\.)*"?|'(?:[^'\\]|\\.)*'?|`[^`]*`?)|(\b\d+(?:\.\d+)?\b)|([A-Za-z_$][\w$]*)/g;let out='',at=0;
    const quoted=(from,start)=>{let end=line.indexOf(state.quote,from);while(end>0&&line[end-1]==='\\')end=line.indexOf(state.quote,end+1);const stop=end<0?line.length:end+3;out+=`<span class="s">${esc(line.slice(start,stop))}</span>`;if(end>=0)state.quote='';at=token.lastIndex=stop};
    if(state.quote)quoted(0,0);
    for(let m;at<line.length&&(m=token.exec(line));){out+=esc(line.slice(at,m.index));if(m[2]&&state.python){state.quote=m[2];quoted(m.index+3,m.index);continue}
      if(m[2]){m[0]=(line.slice(m.index).match(/^(?:"(?:[^"\\]|\\.)*"?|'(?:[^'\\]|\\.)*'?)/)||m)[0];m[3]=m[0];token.lastIndex=m.index+m[0].length}
      const t=esc(m[0]);out+=m[1]?`<span class="c">${t}</span>`:m[3]?`<span class="s">${t}</span>`:m[4]?`<span class="n">${t}</span>`:KW.has(m[0])?`<span class="k">${t}</span>`:t;at=m.index+m[0].length}
    return out+esc(line.slice(at))}
  /**
   * Input: source (object)
   * Output: object
   * Processing: The colouring state at a box's first line: whether it is Python, and whether a docstring opened above it is still open.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function codeState(source){const python=!source.path||/\.pyi?$/i.test(source.path),state={python,quote:''},entry=python&&source.path&&source.from>1?nest.code[source.path]:null;if(!entry?.text)return state;
    if(!entry.quotes){const run={python,quote:''};entry.quotes=entry.text.split('\n').map(l=>{const open=run.quote;highlight(l,run);return open})}
    state.quote=entry.quotes[source.from-1]||'';return state}
  /**
   * Input: source (object), inner (object), all (boolean)
   * Output: object
   * Processing: The code panel for a box (every line, or only the ones that fit) and the height it needs.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function codeHTML(source,inner,all,sizing=inner){const lines=codeLines(source),{font,line,pad}=codeMetrics(sizing,lines?lines.length:0);
    if(!lines)return {html:`<div class="nest-code loading" style="left:${inner.x+pad}px;top:${inner.y+pad}px;width:${inner.w-2*pad}px;font-size:${font}px">Loading code…</div>`,height:0};
    const fit=all?Math.min(lines.length,4000):Math.max(1,Math.floor((inner.h-2*pad)/line)),shown=lines.slice(0,fit),first=source.from||1;
    const colour=codeState(source),rows=shown.map((l,i)=>`<div><i>${first+i}</i>${highlight(l,colour)||' '}</div>`).join('');
    const more=all&&lines.length>fit?`<div class="more">… ${lines.length-fit} more lines; use Edit code to see them all</div>`:'';
    return {html:`<div class="nest-code" style="--w:${inner.w};left:${inner.x+pad}px;top:${inner.y+pad}px;width:${inner.w-2*pad}px;${all?'':`height:${inner.h-2*pad}px;`}font-size:${font}px;line-height:${line}px">${rows}${more}</div>`,height:2*pad+(shown.length+(more?1:0))*line}}
  /**
   * Input: b (object)
   * Output: string
   * Processing: The one-line description shown under a block's name.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function summaryOf(b){if(['service','server'].includes(b.kind)){const eps=Object.values((state.data?.board||{}).endpoints||{}).filter(e=>e.service===b.id);if(eps.length)return eps.slice(0,4).map(e=>`${e.method} ${e.path}`).join(' · ')}
    const l=b.meta?.lines;return b.meta?.summary||b.meta?.description||(l?`lines ${l[0]}–${l[1]}${b.meta?.file?` of ${b.meta.file.split('/').pop()}`:''}`:'')||b.path||b.meta?.language||''}
  /**
   * Input: b (object)
   * Output: string
   * Processing: The status badge for a block: AI-made, generated code, or verified.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function pinMark(b){const held=b?.meta?.pinned||[];return held.length?`<span class="nest-pin" title="You arranged this (${esc(held.join(', '))}), so the whiteboard AI leaves it alone. Click the block to unpin it.">📌</span>`:''}
  function badgeOf(b){if(b.meta?.source==='ai')return `<span class="nest-badge ai">✦ ${esc({anthropic:'claude',user:'you'}[b.meta.by]||b.meta.by||'AI')}</span>`;if(['generated','new','unverified'].includes(b.status))return '<span class="nest-badge gen">Generated</span>';if(b.status==='missing')return '<span class="nest-badge gen">Missing</span>';return ''}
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
   * Processing: The top bar's list of agents connected to this whiteboard, with where each may work.
   * Changed by: Claude Code
   * Date: 2026-11-14
   */
  function renderAgentStrip(){const host=$('#agent-strip');if(!host)return;const agents=(state.data?.board||state.data||{}).agents||{},names=Object.keys(agents).sort();
    if(!names.length){host.innerHTML='<span class="agent-strip-empty" title="Add one with: plovane agent add claude --access read-write">No agents</span>';return}
    host.innerHTML=names.map(name=>{const a=agents[name],grants=(a.grants||[]).filter(g=>g.mode!=='none'),rw=grants.some(g=>g.mode==='read-write')||(a.regions||[]).some(r=>r.mode==='read-write'),any=grants.length||(a.regions||[]).length;
      const where=[...grants.map(g=>`${g.mode} ${g.path==='.'||!g.path?'whole project':g.path}`),...(a.regions||[]).map(r=>`${r.mode} region on layer ${r.layer??'any'}`)].join('\n')||'no access yet';
      return `<button class="agent-chip ${any?(rw?'rw':'ro'):'none'}" style="--hue:${agentHue(name)}" data-action="agent-access" data-agent="${esc(name)}" title="${esc(name)}\n${esc(where)}">${any?(rw?'✎':'👁'):'○'} ${esc(name)}</button>`}).join('')}
  /**
   * Input: b (object), r (object)
   * Output: string
   * Processing: A small tile for a block seen inside its parent's card.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function tileHTML(b,r){const font=Math.min(r.w*.075,r.h*.24),n=childrenOf(b.id).length,hint=n?`${n} inside`:codeSource(b)?'{ } code':'',o=overlayOf(b);
    return `<div class="nest-tile ${esc(b.kind)}-tile${o.cls}" data-tile="${esc(b.id)}" title="${esc(o.tip)}" style="${o.style}--w:${r.w};left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px;font-size:${font}px"><b>${iconOf(b)} ${esc(b.name||b.id)}${pinMark(b)}</b>${o.html}<small>${esc(hint)}</small>${agentChips(b.id,2)}</div>`}
  /**
   * Input: b (object)
   * Output: object
   * Processing: What the switched-on overlays draw on a block (overlays.js); nothing when it is not loaded.
   * Changed by: Claude Code
   * Date: 2026-11-22
   */
  function overlayOf(b){return window.PlovaneOverlays?.decorate(b)||{cls:'',style:'',html:'',tip:''}}
  /**
   * Input: b (object), r (object)
   * Output: string
   * Processing: A card for a block inside the focus, with its own children (or code) previewed inside it.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function cardHTML(b,r){const inner=innerOf(r),font=inner.head*.34,kids=childrenOf(b.id);let inside='';
    if(kids.length)grid(kids.length,inner).forEach((cell,i)=>{inside+=tileHTML(kids[i],cell);nest.items.set(kids[i].id,{level:2,rect:cell,parent:b.id})});
    else if(codeSource(b))inside=codeHTML(codeSource(b),inner,false).html;
    else inside=`<div class="nest-empty" style="left:${inner.x}px;top:${inner.y+inner.h*.35}px;width:${inner.w}px;font-size:${font*.7}px">${esc(summaryOf(b)||b.kind)}</div>`;
    const o=overlayOf(b);
    return `<article class="nest-card ${esc(b.kind)}-card ${state.selected===b.id?'selected':''}${o.cls}" data-block="${esc(b.id)}" title="${esc(o.tip)}" style="${o.style}--w:${r.w};left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px"><header style="height:${inner.head}px;font-size:${font}px"><span class="nest-icon">${iconOf(b)}</span><span class="nest-name">${esc(b.name||b.id)}</span>${pinMark(b)}${badgeOf(b)}${o.html}${agentChips(b.id)}<small>${esc(b.kind)}${summaryOf(b)?' · '+esc(summaryOf(b)):''}</small></header></article>${inside}`}
  /**
   * Input: none
   * Output: object
   * Processing: The block being looked at (top of the zoom path), dropping any that no longer exist.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function focusEntry(){const all=boardBlocks(),v=$('#canvas-viewport');if(!nest.stack.length)nest.stack=[{id:null,w:FRAME_W,h:FRAME_W*Math.max(.45,Math.min(1,(v.clientHeight||600)/(v.clientWidth||1000)))}];
    const bad=nest.stack.findIndex((e,i)=>i>0&&!all[e.id]);if(bad>0)nest.stack=nest.stack.slice(0,bad);return nest.stack[nest.stack.length-1]}
  /**
   * Input: none
   * Output: void
   * Processing: Redraw the focus frame, its cards, their tiles and the arrows between cards (the top of a project is split into sections by sections.js); an empty board says what to do first. A file's code view is marked leaf-view, and the browser's history follows the level shown.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function render(){if(!state.data)return;const top=focusEntry(),all=boardBlocks(),focus=top.id?all[top.id]:null,kids=childrenOf(top.id);nest.items=new Map();nest.sectionHeaders=[];
    let frame={x:0,y:0,w:top.w,h:top.h},inner=innerOf(frame),html='',leafCode=!kids.length&&focus&&codeSource(focus);
    if(leafCode){if(top.h0==null)top.h0=top.h;const code=codeHTML(codeSource(focus),inner,true,innerOf({x:0,y:0,w:top.w,h:top.h0}));if(code.height){top.h=Math.max(top.h,inner.head+code.height+inner.w*.03);frame.h=top.h}html+=code.html}
    else if(kids.length&&!focus&&window.PlovaneSections){const board=state.data.board||state.data,edges=Object.values(board.arrows||{}).map(a=>[a.source,a.target]),s=window.PlovaneSections.layout(kids,frame,inner,{childrenOf,cardHTML,esc,iconOf,summaryOf,badgeOf,overlayOf},edges);if(top.base==null)top.base=top.h;top.h=frame.h=Math.max(top.base,s.height);s.cards.forEach(c=>nest.items.set(c.id,{level:1,rect:c.rect}));nest.sectionHeaders=s.headers;html+=s.html}
    else if(kids.length)grid(kids.length,inner).forEach((cell,i)=>{nest.items.set(kids[i].id,{level:1,rect:cell});html+=cardHTML(kids[i],cell)});
    else html+=`<div class="nest-empty big" style="left:0;top:${frame.h*.42}px;width:${frame.w}px;font-size:${frame.w/55}px">${focus?'Nothing inside this block yet.<br><button data-action="generate-blocks">✦ Generate blocks with AI</button>':state.emptyProject?`This folder has no code yet.<div class="empty-steps">Start by <button data-action="new-file">＋ creating a file</button>, or describe what to build in the box below and press ↑.<br><small>Already have code somewhere else? Open that folder instead: <code>plovane open --dir &lt;folder&gt;</code></small></div>`:tabs.active===MAIN_BOARD?'':'No project files on the board yet.<br><button data-action="import">Import project files</button>'}</div>`;
    top.leaf=!!leafCode;$('#canvas-viewport').classList.toggle('leaf-view',top.leaf);
    const title=focus?`${iconOf(focus)} ${esc(focus.name||focus.id)}`:`▰ ${esc(projectName())}`,sub=focus?summaryOf(focus):'Scroll over a block to zoom into it';
    $('#blocks').innerHTML=`<section class="nest-frame ${leafCode?'code-frame':''}" style="width:${frame.w}px;height:${frame.h}px"><header style="height:${inner.head}px;font-size:${inner.head*.3}px"><b>${title}</b>${focus?badgeOf(focus)+overlayOf(focus).html+agentChips(focus.id,5):''}<small>${esc(sub)}</small></header></section>${html}`;
    drawArrows(frame);bindCards();renderAgentStrip();renderCrumbs();renderFocusBar();renderMinimap();renderSidebar();applyCamera();window.PlovaneLive?.afterRender?.();window.PlovaneOverlays?.afterRender?.();
    $('#change-count').textContent=state.log.length?`${state.log.length} recent ${state.log.length===1?'change':'changes'}`:'No changes yet';notePlace()}
  /**
   * Input: frame (object)
   * Output: void
   * Processing: Arrows between the cards in view; an arrow to a block deeper inside goes to the card holding it.
   *   Arrows between the same two cards become one, labelled with its route or "N API routes"; a very short
   *   arrow (cards side by side) curves up so it can be seen and clicked. With sections.js loaded, arrows are routed through the gaps instead.
   * Changed by: Claude Code
   * Date: 2026-11-27
   */
  function drawArrows(frame){const all=boardBlocks(),board=state.data.board||state.data,holder=id=>{let b=all[id],guard=0;while(b&&guard++<20){const it=nest.items.get(b.id);if(it&&it.level===1)return b.id;b=all[b.parent]}return null};
    const edge=(r,tx,ty)=>{const cx=r.x+r.w/2,cy=r.y+r.h/2,dx=tx-cx,dy=ty-cy,k=1/Math.max(Math.abs(dx)/(r.w/2)||0,Math.abs(dy)/(r.h/2)||0,1e-6);return [cx+dx*Math.min(k,1),cy+dy*Math.min(k,1)]};
    const seen=new Set(),arrows=state.data.arrows?.length?state.data.arrows:Object.values(board.arrows||{});
    const groups=new Map();arrows.forEach(a=>{const s=holder(a.source||a.from||a.source_node_id),t=holder(a.target||a.to||a.target_node_id);if(!s||!t||s===t)return;const key=s+'>'+t;if(!groups.has(key))groups.set(key,{s,t,first:a,endpoints:[],detail:[],ids:[]});const g=groups.get(key);g.ids.push(a.id);(a.meta?.detail||[]).forEach(d=>{if(!g.detail.includes(d))g.detail.push(d)});if(a.endpoint&&!g.endpoints.includes(a.endpoint))g.endpoints.push(a.endpoint)});
    const short=ep=>String(ep).replace(/^[^:]*:/,'');
    if(window.PlovaneSections){const list=[...groups.values()].map(({s,t,first:a,endpoints,detail,ids})=>({s,t,detail,ids,cls:`${a.type||'calls'} ${a.status||''}`,tag:`data-endpoint="${esc(endpoints.join('|'))}" data-source="${esc(s)}" data-target="${esc(t)}"`,label:endpoints.length>1?`${endpoints.length} API routes`:endpoints.length?short(endpoints[0]):(a.label||a.style?.label||(a.type==='api'?'API':''))}));
      $('#connections').setAttribute('width',frame.w);$('#connections').setAttribute('height',frame.h);
      $('#connections').innerHTML=window.PlovaneSections.arrows(list,id=>nest.items.get(id).rect,frame,nest.sectionHeaders||[])+`<defs><marker id="arrowhead" markerWidth="7" markerHeight="7" refX="5" refY="3" orient="auto"><path d="M0,0 L0,6 L6,3 z" fill="#8a82c4"/></marker></defs>`;return}
    const paths=[...groups.values()].map(({s,t,first:a,endpoints})=>{const A=nest.items.get(s).rect,B=nest.items.get(t).rect,[x1,y1]=edge(A,B.x+B.w/2,B.y+B.h/2),[x2,y2]=edge(B,A.x+A.w/2,A.y+A.h/2),bulge=Math.hypot(x2-x1,y2-y1)<frame.w*.05?frame.w*.035:0,cx=(x1+x2)/2,cy=(y1+y2)/2-bulge,label=endpoints.length>1?`${endpoints.length} API routes`:endpoints.length?short(endpoints[0]):(a.label||(a.type==='api'?'API':a.type||''));
      const tag=`data-endpoint="${esc(endpoints.join('|'))}" data-source="${esc(s)}" data-target="${esc(t)}"`;return `<path class="${esc(a.type||'calls')} ${esc(a.status||'')}" ${tag} d="${bulge?`M ${x1} ${y1} Q ${cx} ${cy-bulge} ${x2} ${y2}`:`M ${x1} ${y1} L ${x2} ${y2}`}" marker-end="url(#arrowhead)"/><text ${tag} x="${cx}" y="${cy-frame.w/250}" text-anchor="middle" style="font-size:${frame.w/130}px">${esc(label)}</text>`}).join('');
    $('#connections').setAttribute('width',frame.w);$('#connections').setAttribute('height',frame.h);
    $('#connections').innerHTML=paths+`<defs><marker id="arrowhead" markerWidth="7" markerHeight="7" refX="5" refY="3" orient="auto"><path d="M0,0 L0,6 L6,3 z" fill="#aaa3ca"/></marker></defs>`}
  /**
   * Input: none
   * Output: void
   * Processing: Click selects a card, double-click zooms into it (or into the tile clicked).
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function bindCards(){$$('#blocks .nest-card').forEach(n=>{n.addEventListener('click',e=>{e.stopPropagation();state.selected=n.dataset.block;$$('#blocks .nest-card').forEach(x=>x.classList.toggle('selected',x===n));showSelection(n);window.PlovaneOpen?.open(n.dataset.block)});n.addEventListener('dblclick',e=>{e.stopPropagation();flyInto(n.dataset.block)})});
    $$('#blocks .nest-tile').forEach(n=>{n.addEventListener('click',e=>{e.stopPropagation();const parent=nest.items.get(n.dataset.tile)?.parent;state.selected=n.dataset.tile;const card=parent&&$(`#blocks .nest-card[data-block="${CSS.escape(parent)}"]`);if(card)showSelection(card,n.dataset.tile);window.PlovaneOpen?.open(n.dataset.tile)});n.addEventListener('dblclick',e=>{e.stopPropagation();flyTo(n.dataset.tile)})})}
  /**
   * Input: none
   * Output: void
   * Processing: The zoom path as clickable breadcrumbs.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function renderCrumbs(){const all=boardBlocks(),chain=boardChain(boards.active).slice(0,-1);const parents=chain.map(b=>`<button class="crumb board-crumb" data-action="switch-board" data-board="${esc(b.id)}" title="Switch to ${esc(b.name)}">▦ ${esc(b.name)}</button><span class="crumb-sep">/</span>`).join('');$('#breadcrumbs').innerHTML=parents+nest.stack.map((e,i)=>{const name=e.id?(all[e.id]?.name||e.id):rootTitle();return `${i?'<span class="crumb-sep">/</span>':''}<button class="crumb ${i===nest.stack.length-1?'current':''}${!i&&currentBoard().parent?' board-crumb':''}" data-action="crumb" data-crumb="${i}">${!i&&currentBoard().parent?'▦ ':''}${esc(name)}</button>`}).join('')}
  /**
   * Input: none
   * Output: void
   * Processing: The bar over the canvas naming the focus and offering what can be done with it.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function renderFocusBar(){const top=nest.stack[nest.stack.length-1],b=top?.id?boardBlocks()[top.id]:null,bar=$('#focus-bar');if(!bar)return;const src=b&&(b.path||b.meta?.file),code=b&&(codeSource(b)||b.kind==='file'),folderSub=b&&b.kind==='folder'&&subboardFor(b.id);const canLeave=nest.stack.length>1||!!currentBoard().parent;
    bar.innerHTML=`${canLeave?'<button data-action="zoom-up" title="Up one level (Esc)">↑ Up</button>':''}<span class="focus-name">${b?`${iconOf(b)} ${esc(b.name)}`:'▰ '+esc(rootTitle())}</span>${b&&b.kind==='folder'&&!folderSub?'<button data-action="make-subboard" title="Turn this folder into its own whiteboard (kept in this browser). Zoom in to open it; zoom out past the root to leave.">▦ Make sub-whiteboard</button>':''}${folderSub?`<button data-action="open-subboard" data-board="${esc(folderSub.id)}" title="Open the sub-whiteboard for this folder">▦ Open ${esc(folderSub.name)}</button>`:''}${b&&src&&b.kind!=='folder'?'<button data-action="generate-blocks" title="Let Claude or DeepSeek group this code into blocks">✦ AI blocks</button>':''}${b&&b.kind==='folder'?'<button data-action="generate-blocks" title="Outline every file in this folder">✦ AI blocks for folder</button>':''}${b&&b.kind==='file'?'<button data-action="split-functions" title="One block per function, no AI needed">ƒ Functions</button>':''}${code?'<button data-action="edit-code" title="Open the code to read or edit">✎ Edit code</button>':''}${b?'<button data-action="focus-info">ⓘ</button>':''}`}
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
   * Input: none
   * Output: void
   * Processing: Put the camera on screen: transform, fade level, grid and minimap window.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function applyCamera(){const world=$('#canvas-world');world.style.transform=`translate(${state.x}px,${state.y}px) scale(${state.scale})`;world.style.setProperty('--z',state.scale);updateGrid();updateMiniView()}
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
  function clampScale(s){const top=focusEntry(),v=viewSize(),canLeave=nest.stack.length>1||!!currentBoard().parent,fits=Math.min((v.w-24)/top.w,Math.max(120,v.h-headRoom()-16)/top.h),min=canLeave?1e-6:Math.min(v.w*.25/top.w,fits*.5),smallest=Math.min(...[...nest.items.values()].filter(it=>it.level===1).map(it=>it.rect.w),top.w),max=top.leaf?40/(top.w/95):Math.max(v.w*8/top.w,v.w*1.2/smallest);return Math.max(min,Math.min(max,s))}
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
   *   ends up partly off screen, then glides to fit the screen.
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  function enter(id,rect){const sub=subboardFor(id);if(sub&&sub.id!==boards.active){switchBoard(sub.id);toast(`Entered ${sub.name} whiteboard. Zoom out past the root to return.`);return}const f=FRAME_W/rect.w;remap(f,rect.x,rect.y);nest.stack.push({id,w:FRAME_W,h:rect.h*f});state.selected=null;hidePopup();render();fadeIn();const v=viewSize(),top=focusEntry(),x0=state.x,x1=state.x+top.w*state.scale;if(top.leaf||x0<-v.w*.05||x1>v.w*1.05||state.y+top.h*state.scale<v.h*.3||state.y>v.h*.5)fit(true)}
  /**
   * Input: none
   * Output: boolean
   * Processing: Go up to the parent, keeping the old focus where it is on screen.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function leave(){if(nest.stack.length<2){const cb=currentBoard();if(cb.parent){switchBoard(cb.parent);toast(`Back to ${currentBoard().name}.`);return true}return false}const child=nest.stack.pop();render();const it=nest.items.get(child.id);if(!it){fit();return true}const r=it.rect,f=child.w/r.w;for(const c of [state,nest.target]){if(!c)continue;c.scale*=f;c.x-=r.x*c.scale;c.y-=r.y*c.scale}hidePopup();render();fadeIn();return true}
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
   *   (nest.anchor) enters a card; the camera gliding to fit does not.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function checkDepth(dir){const v=viewSize(),top=focusEntry(),canLeave=nest.stack.length>1||!!currentBoard().parent;
    if(dir<0&&canLeave&&top.w*state.scale<LEAVE_AT*v.w&&(top.leaf||top.h*state.scale<LEAVE_AT*v.h)){leave();return}
    if(dir<=0||!nest.anchor)return;
    const wx=(nest.anchor[0]-state.x)/state.scale,wy=(nest.anchor[1]-state.y)/state.scale;let best=null,bestGap=Infinity;
    for(const [id,it] of nest.items){if(it.level!==1)continue;const r=it.rect,gap=Math.hypot(Math.max(r.x-wx,0,wx-r.x-r.w),Math.max(r.y-wy,0,wy-r.y-r.h));if(gap<bestGap&&gap<r.w/2){best=[id,r];bestGap=gap}}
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
   * Processing: Keep a file's code on screen: scrolling stops at its first and last line and at its sides. Boards are left alone.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function clampLeaf(view){const top=focusEntry();if(!top.leaf)return view;const v=viewSize(),head=headRoom(),hold=(at,size,from,to)=>Math.max(Math.min(from,to-size),Math.min(Math.max(from,to-size),at));
    view.x=hold(view.x,top.w*view.scale,12,v.w-12);view.y=hold(view.y,top.h*view.scale,head,v.h-16);return view}
  /**
   * Input: next (number), cx (number | undefined), cy (number | undefined), smooth (boolean)
   * Output: void
   * Processing: Zoom around a screen point, eased over a few frames, entering or leaving blocks on the way. Zooming out never makes the board bigger, and zooming in never makes it smaller.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function zoomAt(next,cx,cy,smooth=!reducedMotion()){const v=viewSize(),px=cx??v.w/2,py=cy??v.h/2,base=nest.target||{x:state.x,y:state.y,scale:state.scale},want=next/state.scale*base.scale,held=clampScale(want),s=want<base.scale?Math.min(held,base.scale):Math.max(held,base.scale),wx=(px-base.x)/base.scale,wy=(py-base.y)/base.scale;
    nest.target=clampLeaf({x:px-wx*s,y:py-wy*s,scale:s});nest.anchor=[px,py];nest.pendingEnter=null;if(!smooth){Object.assign(state,nest.target);nest.target=null;applyCamera();checkDepth(Math.sign(s-base.scale));return}if(!nest.anim)nest.anim=requestAnimationFrame(stepCamera)}
  /**
   * Input: none
   * Output: void
   * Processing: One animation frame of the camera easing toward its target. Position moves in step with the scale, so
   *   what is under the pointer stays under it the whole way and the card entered is the one pointed at.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function stepCamera(){nest.anim=0;const t=nest.target;if(!t)return;const before=state.scale,k=.28;state.scale=before*Math.pow(t.scale/before,k);const span=t.scale-before,move=Math.abs(span)<before*1e-4?k:(state.scale-before)/span;state.x+=(t.x-state.x)*move;state.y+=(t.y-state.y)*move;
    const done=Math.abs(Math.log(t.scale/state.scale))<.002&&Math.abs(t.x-state.x)<.5&&Math.abs(t.y-state.y)<.5;if(done){Object.assign(state,t);nest.target=null;const id=nest.pendingEnter;nest.pendingEnter=null;const it=id&&nest.items.get(id);if(it&&it.level===1){enter(id,it.rect);return}}applyCamera();checkDepth(Math.sign(state.scale-before));if(nest.target&&!nest.anim)nest.anim=requestAnimationFrame(stepCamera)}
  /**
   * Input: animate (boolean)
   * Output: void
   * Processing: Fit the focus in the canvas, clear of the tool palette on the left (code frames show from the top).
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  /**
   * Input: none
   * Output: number
   * Processing: Pixels at the top of the board covered by the toolbar, overlay bar and editor tabs.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function headRoom(){return Math.max(104,(parseFloat($('#canvas-viewport').style.getPropertyValue('--focus-top'))||0)+3)}
  document.addEventListener('plovane:bars',()=>{if(state.data&&state.fitted&&headRoom()!==fit.head)fit()});
  function fit(animate=false){if(!state.data)return;state.fitted=true;nest.anchor=null;if(reducedMotion())animate=false;const top=focusEntry(),v=viewSize(),head=fit.head=headRoom(),pal=$('.studio-palette'),vp=$('#canvas-viewport').getBoundingClientRect(),left=pal&&pal.offsetParent&&pal.getBoundingClientRect().left-vp.left<vp.width/2?Math.max(12,pal.getBoundingClientRect().right-vp.left+10):12,room={w:v.w-left-12,h:Math.max(120,v.h-head-16)},visibleH=top.leaf?Math.min(top.h,top.w*room.h/room.w):top.h,s=Math.min(room.w/top.w,room.h/visibleH),goal={scale:s,x:left+(room.w-top.w*s)/2,y:head+(top.leaf?0:(room.h-top.h*s)/2)};
    if(animate){nest.target=goal;if(!nest.anim)nest.anim=requestAnimationFrame(stepCamera)}else{nest.target=null;Object.assign(state,goal);applyCamera()}}
  /**
   * Input: id (string)
   * Output: void
   * Processing: Zoom smoothly into a card in view until it becomes the focus.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function flyInto(id){const it=nest.items.get(id);if(reducedMotion()&&it&&it.level===1&&enterable(id)){enter(id,it.rect);fit();return}if(!it||!enterable(id)){openBlock(id);return}if(it.level!==1){flyTo(id);return}const v=viewSize(),r=it.rect,head=headRoom(),rh=Math.max(120,v.h-head-16),s=clampScale(Math.min((v.w-24)/r.w,rh/r.h));nest.target={scale:s,x:v.w/2-(r.x+r.w/2)*s,y:head+rh/2-(r.y+r.h/2)*s};nest.pendingEnter=id;nest.anchor=null;if(!nest.anim)nest.anim=requestAnimationFrame(stepCamera)}
  /**
   * Input: id (string)
   * Output: void
   * Processing: Jump straight to any block: rebuild the zoom path from the project down to it and fit it. The action
   *   popup of the block clicked before is closed, since it would float over the new view.
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function flyTo(id){const all=boardBlocks();if(!all[id])return;hidePopup();const chain=[];let b=all[id],guard=0;while(b&&guard++<40){chain.unshift(b.id);b=all[b.parent]}
    nest.stack=nest.stack.slice(0,1);focusEntry();for(const next of chain){const top=nest.stack[nest.stack.length-1],kids=childrenOf(top.id),i=kids.findIndex(k=>k.id===next);if(i<0||!enterable(next))break;const r=grid(kids.length,innerOf({x:0,y:0,w:top.w,h:top.h}))[i];nest.stack.push({id:next,w:FRAME_W,h:r.h*FRAME_W/r.w})}
    if(nest.stack[nest.stack.length-1].id!==id)state.selected=id;render();fit();fadeIn()}
  /**
   * Input: none
   * Output: void
   * Processing: The overview map: the focus frame, its cards and the part of it on screen.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function renderMinimap(){const mini=$('.mini-inner');if(!mini)return;const top=focusEntry(),rect=mini.getBoundingClientRect(),k=Math.min((rect.width-8)/top.w,(rect.height-8)/top.h)||0;nest.mini={k,ox:(rect.width-top.w*k)/2,oy:(rect.height-top.h*k)/2};
    mini.innerHTML=[...nest.items].filter(([,it])=>it.level===1).map(([id,it])=>{const b=boardBlocks()[id]||{};return `<i class="mini-rect ${esc(b.kind||'')}" title="${esc(b.name||id)}" style="left:${nest.mini.ox+it.rect.x*k}px;top:${nest.mini.oy+it.rect.y*k}px;width:${Math.max(2,it.rect.w*k)}px;height:${Math.max(2,it.rect.h*k)}px"></i>`}).join('')+'<i class="mini-view"></i>';updateMiniView()}
  /**
   * Input: none
   * Output: void
   * Processing: Move the minimap's window to match the camera.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function updateMiniView(){const view=$('.mini-inner .mini-view'),m=nest.mini;if(!view||!m)return;const v=viewSize();view.style.cssText=`left:${m.ox+(-state.x/state.scale)*m.k}px;top:${m.oy+(-state.y/state.scale)*m.k}px;width:${v.w/state.scale*m.k}px;height:${v.h/state.scale*m.k}px`}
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
   * Processing: Ask the chosen AI to outline a block's file (or folder) as nested blocks; explain the options when there is no key.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  async function generateBlocks(b){if(!b){toast('Zoom into a file or folder first.',true);return}const path=b.kind==='folder'?(b.path||''):(b.meta?.file||b.path);if(path==null){toast('This block has no code behind it.',true);return}const provider=$('#provider-select')?.value||'anthropic';
    toast(`${providerLabel(provider)} is reading ${path||'the project'}…`);try{const data=await request('command',{method:'POST',body:JSON.stringify({command:`/blocks generate ${quoteArg(path||'.')} --provider ${provider}`})});const r=data.result||{};await refresh();toast(`${r.blocks||0} blocks made by ${providerLabel(provider)}${r.failed?.length?`; ${r.failed.length} files failed`:''}.`);const owner=b.kind==='folder'?b.id:(boardBlocks()[r.files?.[0]?.block]?r.files[0].block:b.id);flyTo(owner)}
    catch(e){if(/API key/i.test(e.message))openModal('Connect an AI to make blocks',`<p>${esc(e.message)}</p><div class="modal-actions"><button class="secondary" data-action="split-functions">ƒ One block per function (no AI)</button><button data-action="connections">Add an API key…</button></div>`,'AI BLOCKS');else toast(e.message,true)}}
  /**
   * Input: b (object)
   * Output: Promise<void>
   * Processing: Blocks for a file without AI: its functions, with their statements inside.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function splitFunctions(b){const path=b&&(b.meta?.file||b.path);if(!path){toast('Zoom into a file first.',true);return}try{if(!await rebuildSteps(path,2))return;$('#modal').open&&$('#modal').close();await refresh();const owner=Object.values(boardBlocks()).find(x=>x.kind==='file'&&x.path===path);if(owner)flyTo(owner.id)}catch(e){toast(e.message,true)}}
  /**
   * Input: path (string), detail (number)
   * Output: Promise<object | null>
   * Processing: Redraw a file's blocks at a level of detail. Step edits not compiled into the code yet would be lost, so ask before discarding them; null when the person keeps them.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function rebuildSteps(path,detail){const view=extra=>request('command',{method:'POST',body:JSON.stringify({command:`/blocks view ${quoteArg(path)} --detail ${detail}${extra}`})});
    try{return await view('')}catch(e){if(e.code!=='CONFLICT'||!/--discard/.test(e.message))throw e}
    const go=await askConfirm('Discard your step edits?',`Some steps of ${path} have edits that are not in the code yet. Showing it at another level of detail rebuilds the steps from the code and drops those edits. To keep them, cancel and compile them first with /compile.`,{ok:'Discard edits',cancel:'Keep edits'});return go?view(' --discard'):null}
  /**
   * Input: b (object)
   * Output: Promise<void>
   * Processing: Open a block's file in the code editor, scrolled to and selecting the block's lines; a whole file opens at line 1.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function editCode(b){const src=codeSource(b),path=src?.path||(b?.kind==='file'?b.path:null);if(!path){toast('This block has no file to edit.',true);return}
    try{const data=await request('command',{method:'POST',body:JSON.stringify({command:`/open ${quoteArg(path)}`})}),text=data.result?.content??'',ed=$('#code-editor'),area=$('#code-editor textarea');ed.dataset.path=path;ed.base=text;area.value=text;$('#code-editor .editor-path').textContent=path;ed.hidden=false;area.setSelectionRange(0,0);area.scrollTop=area.scrollLeft=0;syncGutter();area.focus({preventScroll:true});
      if(src&&src.to!==Infinity){const lines=text.split('\n'),start=lines.slice(0,src.from-1).join('\n').length+(src.from>1?1:0),end=lines.slice(0,src.to).join('\n').length;area.setSelectionRange(start,end);area.scrollTop=(src.from-3)*parseFloat(getComputedStyle(area).lineHeight)}}catch(e){toast(e.message,true)}}
  /**
   * Input: none
   * Output: void
   * Processing: Line numbers beside the editor, scrolled with it.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function syncGutter(){const area=$('#code-editor textarea'),gutter=$('#code-editor .editor-gutter'),n=area.value.split('\n').length;if(gutter.childElementCount!==n)gutter.textContent=Array.from({length:n},(_,i)=>i+1).join('\n');gutter.scrollTop=area.scrollTop;$('#code-editor').classList.toggle('dirty',area.value!==$('#code-editor').base)}
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Save the editor's text to the file (refused if the file changed meanwhile); undo restores it.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  async function saveCode(){const ed=$('#code-editor'),path=ed.dataset.path,content=$('#code-editor textarea').value;try{const data=await request('op',{method:'POST',body:JSON.stringify({op:'file.save',args:{path,content,base:ed.base}})});ed.base=content;syncGutter();delete nest.code[path];toast(data.result?.changed===false?'No changes to save.':`Saved ${path}. ⌘Z on the board undoes it.`);(data.notes||[]).forEach(n=>toast(n));await refresh()}catch(e){toast(e.message,true)}}
  /**
   * Input: none
   * Output: void
   * Processing: Close the editor, asking first when there are unsaved edits.
   * Changed by: Claude Code
   * Date: 2026-11-10
   */
  function closeEditor(){const ed=$('#code-editor');if($('#code-editor textarea').value!==ed.base&&!confirm('Discard your unsaved edits?'))return;ed.hidden=true}
  function renderSidebar(){
    const board=state.data.board||state.data,blocks=Object.values(board.blocks||{}),host=$('#sidebar-content');
    if(state.tab==='files'&&window.PlovaneWorkbench){host.innerHTML=window.PlovaneWorkbench.explorerHTML()}else if(state.tab==='files'){
      const folders=blocks.filter(b=>b.kind==='folder'),files=blocks.filter(b=>b.kind==='file');
      host.innerHTML=`<div class="side-section-title">PROJECT FILES <button data-action="new-file">＋</button></div><div class="tree-row selected"><span class="tree-icon">⌄</span><span class="tree-icon">▰</span>${esc(projectName())}</div>${folders.map(f=>`<div class="tree-row tree-indent" data-open="${esc(f.id)}"><span class="tree-icon">⌄</span><span class="tree-icon">▰</span>${esc(f.name)}</div>${files.filter(x=>inFolder(x,f)).map(x=>`<div class="tree-row tree-indent" data-open="${esc(x.id)}"><span class="tree-icon file">▧</span>${esc(x.name)}<span class="tree-count">${x.status==='generated'?'●':''}</span></div>`).join('')}`).join('')}${files.filter(x=>!folders.some(f=>inFolder(x,f))).map(x=>`<div class="tree-row tree-indent" data-open="${esc(x.id)}"><span class="tree-icon file">▧</span>${esc(x.name)}</div>`).join('')}${folders.length||files.length?'':'<div class="empty-state">No files on the board yet. Use File › Import project, or ＋ to create one.</div>'}`;
    }else if(state.tab==='overlays'&&window.PlovaneOverlays){
      host.innerHTML=window.PlovaneOverlays.panelHTML();
    }else if(state.tab==='agents'){
      host.innerHTML=agentsPanel(board);
    }else if(state.tab==='activity'){
      host.innerHTML=activityPanel();
    }else if(state.tab==='services'){
      const svcs=blocks.filter(b=>['service','server','database','external'].includes(b.kind));
      host.innerHTML=`<div class="side-section-title">SERVICES <button data-action="service-new" title="Add a service">＋</button></div>${svcs.map(s=>`<div class="service-card"><b>${iconOf(s)} &nbsp;${esc(s.name)}</b><small>${esc(s.meta?.language||s.kind)} · ${Object.values(board.endpoints||{}).filter(e=>e.service===s.id).length||'—'} endpoints</small></div>`).join('')||'<div class="empty-state">No services on this layer.</div>'}`;
    }else{
      const code=blocks.filter(b=>['file','function','code'].includes(b.kind));
      host.innerHTML=`<div class="side-section-title">CODE & PROVENANCE <button data-command="/history">◷</button></div>${code.map(b=>`<div class="code-card"><div class="tree-row" data-open="${esc(b.id)}"><span class="tree-icon file">${kinds[b.kind]}</span>${esc(b.name)}<span class="tree-count">${b.status==='generated'?'NEW':'✓'}</span></div><small style="display:block;padding:2px 7px;color:#a1a6b0;font-size:8px">${esc(b.path||(b.meta?.prompt?`Prompt: ${b.meta.prompt}`:b.meta?.library?'Verified library':b.kind))} · ${Number(b.meta?.tokens||0)} tokens</small></div>`).join('')||'<div class="empty-state">Select a file to inspect its source.</div>'}`;
    }
    host.onclick=e=>{if(e.target.closest('[data-action],[data-command]'))return;const open=e.target.closest('[data-open]');if(open){closeDiagram();flyTo(open.dataset.open)}};
  }
  /**
   * Input: node (HTMLElement), id (string)
   * Output: none (shows the selection popup)
   * Processing: The actions for a clicked block, above it; Code only for a block with a source file, so a folder never offers it.
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function showSelection(node,id=node.dataset.block){const p=$('#selection-popup'),r=node.getBoundingClientRect(),v=$('#canvas-viewport').getBoundingClientRect(),b=boardBlocks()[id];if(!b)return;p.style.top=`${Math.max(52,r.top-v.top-40)}px`;p.innerHTML=`${enterable(id)?`<button data-action="zoom-into" data-block="${esc(id)}">⤢ Zoom in</button>`:''}<button data-action="info">ⓘ Details</button>${(b.path||b.meta?.file)?'<button data-action="generate-blocks">✦ AI blocks</button>':''}${codeSource(b)?.path?'<button data-action="edit-code">✎ Code</button>':''}<button data-action="edit">Rename</button><button data-action="connect">↗ Connect</button>`;p.classList.add('show');const side=$('.op-panel'),limit=side?side.offsetLeft:v.width;p.style.left=`${Math.max(8,Math.min(limit-p.offsetWidth-8,r.left-v.left))}px`}
  function openModal(title,body,eyebrow='PLOVANE'){ $('#modal-title').textContent=title;$('#modal-eyebrow').textContent=eyebrow;$('#modal-body').innerHTML=body;if(!$('#modal').open)$('#modal').showModal();if($('#toast').classList.contains('show'))raiseToast() }
  function openBlock(id){const board=state.data.board||state.data,b=board.blocks?.[id];if(!b)return;state.selected=id;const p=position(b),arrows=(state.data.arrows||Object.values(board.arrows||{})).filter(a=>a.source===id||a.target===id);let body=`<div class="row"><b>${esc(b.kind)}</b> · ${esc(b.status||'verified')}<br><span class="muted">${esc(b.path||b.id)} · Layer ${b.layer}</span></div><div class="row">Position ${Math.round(p.x)}, ${Math.round(p.y)} · ${p.w||b.w} × ${p.h||b.h}</div>`;if(b.kind==='code'||b.kind==='function')body+=`<div class="row">Source · ${esc(b.path||b.meta?.file||b.name)}</div><button data-action="open-code" data-block="${esc(id)}">Show code</button>`;if(b.kind==='file')body+=`<div class="row">Source · ${esc(b.path||b.name)}</div><button data-action="open-code" data-block="${esc(id)}">Open source</button>`;body+=`<div class="row"><b>Connections (${arrows.length})</b><br>${arrows.map(a=>`${esc(a.type)} · ${esc(a.endpoint||`${a.source} → ${a.target}`)} · ${esc(a.status)}`).join('<br>')||'No connections'}</div><div class="row">Provenance · ${b.status==='generated'?'Generated code awaiting approval':b.meta?.library?'Verified library code':b.meta?.source==='ai'?'Drawn by the whiteboard AI':b.path||b.meta?.file?'Your project\'s own code':'Drawn on the whiteboard'}<br><span class="muted">${esc(b.meta?.prompt||'Prompt provenance available in project history')} · ${Number(b.meta?.tokens||0)} tokens</span></div>`;openModal(b.name,body,'BLOCK DETAILS');render()}
  function record(prompt,data){const entry={prompt,at:new Date().toISOString(),tokens:Math.max(1,Math.ceil(prompt.trim().split(/\s+/).length*1.35)),result:data?.result?.message||data?.result?.id||'Command completed',kind:'prompt'};state.log.unshift(entry);state.log=state.log.slice(0,100);state.lastPrompt=prompt;localStorage.setItem('plovane-prompt-history',JSON.stringify(state.log));$('#token-count').textContent=`${state.log.reduce((n,x)=>n+x.tokens,0)} tokens`;$('#change-count').textContent=`${state.log.length} recent ${state.log.length===1?'change':'changes'}`;render()}
  /**
   * Input: result (object: what a command returned)
   * Output: string (HTML)
   * Processing: A result for people: project health, API checks, security scans, snapshots and Git status in sentences and rows, /template list as one row per template to pick from, and anything else as named fields (readable).
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function resultHTML(result){const r=result||{},verdict=(good,text)=>`<div class="result-verdict ${good?'good':'bad'}">${good?'✓':'⚠'} ${esc(text)}</div>`,count=(n,one,many)=>`${n} ${n===1?one:many}`,all=boardBlocks(),nameOf=id=>all[id]?.path||all[id]?.name||id;
    if('healthy' in r){const list=r.problems||[],failing=r.failing_test_files||[];return verdict(r.healthy,r.healthy?'No problems found. Every block and arrow matches the code.':`${count(list.length,'problem','problems')} found.`)+list.map(p=>`<div class="row"><b>${esc(nameOf(p.block||p.arrow||''))}</b><br>${esc(p.problem)}</div>`).join('')+(r.tests_run?`<div class="row">${failing.length?`Failing tests: ${failing.map(esc).join(', ')}`:'The tests pass.'}</div>`:'<p class="muted">Tests were not run. <code>/health --run-tests</code> runs them too.</p>')}
    if('checked' in r&&Array.isArray(r.problems))return verdict(!r.problems.length,resultSentence('',r))+r.problems.map(p=>`<div class="row"><b>${esc(p.endpoint||nameOf(p.caller||p.arrow||''))}</b><br>${esc(p.problem)}</div>`).join('');
    if(Array.isArray(r.weak_spots)&&'scanned' in r){const more=(r.found||0)-r.weak_spots.length;return verdict(!r.found,resultSentence('',r))+r.weak_spots.map(w=>`<div class="row weak-spot ${esc(w.severity||'')}"><b>${esc(w.why||w.kind)}</b> <span class="severity">${esc(w.severity||'')}</span><br><span class="muted">${esc(w.file)}, line ${Number(w.line)||0}</span>${w.code?`<code class="weak-code">${esc(w.code)}</code>`:''}</div>`).join('')+(more>0?`<p class="muted">and ${more} more</p>`:'')}
    if(r.saved&&r.path)return verdict(true,resultSentence('',r))+`<p class="muted">Kept in ${esc(r.path)}. <code>/snapshot ${esc(r.saved)} --restore</code> brings it back.</p>`;
    if('branch' in r&&Array.isArray(r.changed)){const sync=[r.ahead?`${count(r.ahead,'commit','commits')} to push`:'',r.behind?`${count(r.behind,'commit','commits')} to pull`:''].filter(Boolean).join(', ');return `<div class="row"><b>Branch ${esc(r.branch)}</b><br>${esc(sync||(r.ahead==null?'Not connected to a remote branch':'Up to date with the remote branch'))}</div><div class="row"><b>${r.changed.length?count(r.changed.length,'changed file','changed files'):'No uncommitted changes'}</b>${r.changed.map(c=>`<br><code>${esc(c.state||'')}</code> ${esc(c.path)}`).join('')}</div>`}
    if(!Array.isArray(r.templates))return readable(result);const rows=r.templates.map(t=>`<button class="template-row" data-action="use-template" data-template="${esc(t.name)}"><b>${esc(t.name)}</b><span>${esc(t.description||'')}</span><small>${Number(t.blocks)||0} blocks${t.slots?.length?` · slots for ${esc(t.slots.join(', '))}`:''}${t.builtin?' · built in':''}</small></button>`).join('');return rows?`<div class="template-list">${rows}</div><p class="muted">Pick one to place it with <code>/template apply</code>.</p>`:'<div class="empty-state">No templates yet. Save a layer as one with /template create.</div>'}
  /**
   * Input: value (any), depth (number)
   * Output: string (HTML)
   * Processing: Any other result in words instead of JSON: names and values, lists as bullets, text of several lines as a code block.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function readable(value,depth=0){if(value==null||value==='')return '<span class="muted">none</span>';if(typeof value==='boolean')return value?'yes':'no';if(typeof value!=='object')return String(value).includes('\n')?`<pre>${esc(value)}</pre>`:esc(value);if(depth>5)return `<code>${esc(JSON.stringify(value))}</code>`;
    if(Array.isArray(value))return value.length?`<ul class="result-list">${value.map(v=>`<li>${readable(v,depth+1)}</li>`).join('')}</ul>`:'<span class="muted">none</span>';
    const keys=Object.keys(value);if(!keys.length)return '<span class="muted">none</span>';const label=k=>{const t=/^[a-z][a-z0-9_]*$/.test(k)?k.replaceAll('_',' '):k;return t===k&&!/^[a-z]+$/.test(k)?t:t.charAt(0).toUpperCase()+t.slice(1)};
    return `<dl class="result-fields">${keys.map(k=>`<div><dt>${esc(label(k))}</dt><dd>${readable(value[k],depth+1)}</dd></div>`).join('')}</dl>`}
  const RESULT_TITLES=[[/^\/health\b/,'Project health'],[/^\/endpoint check\b/,'API connections'],[/^\/security scan\b/,'Security scan'],[/^\/snapshot\b/,'Snapshot']];
  /**
   * Input: command (string), confirm (boolean), prompt (string), onError ((error) => void | null)
   * Output: Promise<void>
   * Processing: Run a slash command: ask first when it needs confirming, then refresh and say in one sentence what it did.
   *   /history with no block opens the project history, because the backend command only covers one block. A result
   *   that changes nothing, or that lists problems, is shown with resultHTML. An error is a toast, or goes to onError.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function runCommand(command,confirm=false,prompt=command,onError=null){if(/^\/history$/i.test(command.trim())){showHistory();return true}try{const data=await request('command',{method:'POST',body:JSON.stringify({command,confirm})});if(data.status==='needs_confirmation'){openModal('Review before applying',`<p>${esc(data.message||'This command needs confirmation.')}</p>${data.preview&&Object.keys(data.preview).length?readable(data.preview):''}<div class="modal-actions"><button class="secondary" data-action="close-modal">Cancel</button><button data-action="confirm-command" data-command="${esc(command)}">Review & apply</button></div>`,'CONFIRMATION REQUIRED');return false}record(prompt,data);await refresh();const changed=Object.keys(data.changes||{}).length>0,report=data.result?.problems?.length||data.result?.weak_spots?.length;if((!changed||report)&&data.result&&!data.result.saved&&!(data.result.diff||data.diff)){openModal(RESULT_TITLES.find(([re])=>re.test(command))?.[1]||command.split(' ').slice(0,2).join(' '),`${data.notes?`<div class="row">${esc([].concat(data.notes).join(' '))}</div>`:''}${resultHTML(data.result)}`,'RESULT');return true}toast(resultSentence(command,data.result));const result=data.result||{};if(result.diff||data.diff){const diff=result.diff||data.diff,next=result.next||'';openModal('Review generated changes',`<p>Review this generated diff before it changes project files. Affected tests run in the backend sandbox.</p><pre>${esc(diff)}</pre>${result.tests?`<div class="row">Tests · ${result.tests.passed===false?'failed':'passed'} ${result.tests.passed===false&&result.tests.output?`<pre>${esc(result.tests.output)}</pre>`:''}</div>`:''}<div class="modal-actions"><button class="secondary" data-action="close-modal">Keep reviewing</button>${next.startsWith('/compile apply')?`<button data-action="apply-compile" data-command="${esc(next)}">Approve & apply</button>`:''}</div>`,'GENERATED CODE');}return true}catch(e){if(onError)onError(e);else toast(e.message,true);return false}}
  /**
   * Input: command (string)
   * Output: Promise<string>
   * Processing: Run a command for a dialog that stays open when it is refused: the reason, or nothing when it ran.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function commandProblem(command){let why='';await runCommand(command,false,command,e=>{why=e.message||'That did not work.'});return why}
  async function refresh(){let data;try{data=await request('board')}catch(error){goOffline(error);return false}
    state.data=data;state.online=true;state.demo=false;clearTimeout(goOffline.timer);const banner=$('#offline-banner');if(banner)banner.hidden=true;useProject(data.project);$('#breadcrumbs').title=data.project||'';showProject();renderTabs();window.PlovaneStudio?.refresh?.();if(data.file_error&&data.file_error!==refresh.lastError)toast(data.file_error,true);refresh.lastError=data.file_error;
    if(await autoImport())try{state.data=await request('board')}catch(_){}
    if(tabs.active===MAIN_BOARD)try{localStorage.setItem(BOARD_CACHE_KEY,JSON.stringify(state.data))}catch(_){}
    render();applyFlash();return true}
  /**
   * Input: error (Error)
   * Output: void
   * Processing: The board could not be loaded: keep what is on screen (or show a saved copy, or the example), say so in a banner, and keep trying.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function goOffline(error){state.online=false;if(!state.data){const cached=store(BOARD_CACHE_KEY,null);if(cached){state.data=cached;$('#breadcrumbs').title=cached.project||''}else state.data=demoBoard();render()}
    let banner=$('#offline-banner');if(!banner){banner=document.createElement('div');banner.id='offline-banner';banner.className='offline-banner';banner.setAttribute('role','alert');document.body.append(banner)}
    banner.innerHTML=`<span><b>${state.demo?'This is an example, not your project.':'Not connected: this may be out of date.'}</b> ${esc(error.message)}</span><button data-action="reconnect">Try again</button>`;banner.hidden=false;
    clearTimeout(goOffline.timer);goOffline.timer=setTimeout(reconnect,5000)}
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Load the board again after a failure, and start whatever needs the server.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  async function reconnect(){if(!state.commands.length)try{state.commands=(await request('commands')).commands||[]}catch(_){}if(!state.data||state.demo)await loadBoards();const first=state.demo;if(!await refresh())return;if(first){nest.stack=[];render();fit()}connectEvents();if(!providerList.length)loadProviders()}
  // Switching overlays or roles only changes what is shown, but the server keeps it on the undo stack with the edits.
  const VIEW_OPS=new Set(['overlay.on','overlay.off','role.use']);
  /**
   * Input: action (string)
   * Output: Promise<void>
   * Processing: Undo or redo one change, after any undo or redo still running, so pressing it twice quickly takes two steps in order.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function history(action){return history.queue=(history.queue||Promise.resolve()).then(()=>stepHistory(action))}
  /**
   * Input: action (string)
   * Output: Promise<string | null>
   * Processing: The operation the next undo or redo would act on, without doing it.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function nextInHistory(action){const data=await request('op',{method:'POST',quiet:true,body:JSON.stringify({op:`history.${action}`,args:{},dry_run:true})});return data.result?.[`would_${action}`]||null}
  /**
   * Input: action (string)
   * Output: Promise<void>
   * Processing: Undo or redo the last edit, saying which one it was. Undo steps past overlay and role switches made since, and redo
   *   brings them back with the edit, so neither is used up on them; when nothing is left to undo they are put back.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function stepHistory(action){const step=a=>request(a,{method:'POST',body:'{}'}).then(d=>d?.result||d),shown=()=>JSON.stringify(state.data?.overlays?.active||[]),before=shown();let skipped=0;
    try{if(action==='undo')while(VIEW_OPS.has(await nextInHistory('undo'))){await step('undo');skipped++}
      let done;try{done=await step(action)}catch(e){while(skipped-->0)await step('redo');throw e}
      if(action==='redo')while(VIEW_OPS.has(await nextInHistory('redo')))await step('redo');
      (done.files||[]).forEach(f=>delete nest.code[f]);if(done.files?.length)window.PlovaneWorkbench?.refreshFiles?.();
      await refresh();toast(resultSentence(`/${action}`,done)+(skipped&&shown()!==before?' Overlays are as they were then; redo brings both back.':''))}
    catch(e){await refresh();toast(e.message,true)}}
  /**
   * Input: command (string), result (object)
   * Output: string
   * Processing: One plain sentence for what a command just did, for the common commands; "Done." otherwise.
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  function resultSentence(command,result){const r=result||{},n=(x,one,many)=>`${x} ${x===1?one:many}`;
    if(r.action==='undo'||r.action==='redo'){const label=(state.commands||[]).find(c=>c.op===r.op)?.command||r.op||'the last change';return `${r.action==='undo'?'Undid':'Redid'} ${label}${r.files?.length?` (${n(r.files.length,'file','files')} restored)`:''}.`}
    if(r.message)return r.message;
    if('healthy' in r)return r.healthy?'Project health: no problems found.':`Project health: ${n(r.problems?.length||0,'problem','problems')} found.`;
    if(r.saved&&r.path)return `Saved the snapshot “${r.saved}”.`;
    if('scanned' in r&&'found' in r)return `Security scan: ${r.found?n(r.found,'weak spot','weak spots'):'no weak spots'} in ${n(r.scanned,'file','files')}.`;
    if('problems' in r&&'checked' in r)return r.problems.length?`${n(r.problems.length,'API problem','API problems')} found.`:'All API connections check out.';
    if('routes' in r&&'arrows' in r)return `Found ${n(r.routes,'API route','API routes')} and ${n(r.arrows,'call','calls')} to them.`;
    if('files_found' in r)return `Imported ${n(r.files_found,'file','files')}.`;
    return r.id?`Done: ${r.id}.`:'Done.'}

  function promptCommand(text){
    const v=text.trim();if(!v)return;
    if(v.startsWith('/'))return v;
    let m=v.match(/\b(?:add|create)\s+(?:a\s+)?(service|server|database|queue|external|folder|group|agent)\s+(?:called|named)\s+["“]?([^"”]+?)["”]?\s*$/i);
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
   * Processing: Run what is in the prompt box: a slash command, or a plain-English request to the whiteboard AI. The box empties while it runs; a prompt that fails comes back.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function submitPrompt(){const input=$('#prompt-input'),text=input.value.trim();if(!text)return;if(!text.startsWith('/')&&state.planning){toast('Plovane is still working on your last request. Your new one stays in the box.',true);return}if(/^\/filetree\b/i.test(text)){input.value='';resizePrompt();$('#autocomplete').hidden=true;layout.sideOpen=!layout.sideOpen;applyLayout();toast(`File tree ${layout.sideOpen?'opened':'closed'}.`);return}if(/^\/whiteboards?\b/i.test(text)){input.value='';resizePrompt();$('#autocomplete').hidden=true;openMissionControl();return}if(/^\/agent\s+add\b/i.test(promptCommand(text)||'')){input.value='';resizePrompt();openCli(promptCommand(text)+' ');toast('Agents are added in the Plovane CLI. Press Enter there to add it.');return}input.value='';resizePrompt();$('#autocomplete').hidden=true;if(text.startsWith('/'))runCommand(text,false,text).then(ok=>{if(!ok)keepPrompt(text)});else planPrompt(text)}
  /**
   * Input: text (string)
   * Output: void
   * Processing: Put a prompt that did not run back in the box, unless something new was typed there meanwhile.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function keepPrompt(text){const input=$('#prompt-input');if(!text||input.value.trim())return;input.value=text;input.dispatchEvent(new Event('input'));$('#autocomplete').hidden=true}
  // A plain-English prompt runs straight away: the server gives the AI the code as background context, applies its
  // whiteboard commands as one undoable change, and only stops to ask before deleting something.
  // Each step is announced as a "plovane:prompt" event, so the bottom chat (agent-chat.js) can show the conversation.
  function promptEvent(detail){document.dispatchEvent(new CustomEvent('plovane:prompt',{detail}))}
  /**
   * Input: prompt (string), typed (string: what to put back in the box if it fails)
   * Output: Promise<boolean>
   * Processing: Send a plain-English request to the whiteboard AI and apply its answer. On failure the text returns to the box, and a missing or refused key is flagged so the chat offers to add one.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function planPrompt(prompt,typed=prompt){if(state.planning){toast('Plovane is still working on your last request.',true);return false}state.planning=true;$('#send-prompt').classList.add('busy');promptEvent({prompt,status:'sent'});try{const data=await request('prompt/run',{method:'POST',body:JSON.stringify({prompt,provider:$('#provider-select')?.value||'anthropic'})});await promptDone(prompt,data)}catch(error){promptEvent({prompt,status:'error',text:error.message,key:error.code==='LLM_UNAVAILABLE'&&/\bkey\b/i.test(error.message)});toast(error.message,true);keepPrompt(typed)}finally{state.planning=false;$('#send-prompt').classList.remove('busy')}return true}
  async function promptDone(prompt,data,runId){if(data.status==='needs_confirmation'){promptEvent({prompt,status:'needs_confirmation',text:data.message||'This change removes something.',commands:data.commands||[],run_id:data.run_id});state.pendingPrompts=state.pendingPrompts||{};state.pendingPrompts[data.run_id]={prompt,tokens:data.tokens||{}};openModal('Confirm before deleting',`<p>${esc(data.message||'This change removes something.')}</p><pre>${esc((data.commands||[]).join('\n'))}</pre><div class="modal-actions"><button class="secondary" data-action="close-modal">Cancel</button><button data-action="confirm-prompt-plan" data-plan-id="${esc(data.run_id)}">Confirm</button></div>`,'CONFIRMATION REQUIRED');return}if($('#modal').open)$('#modal').close();const usage=data.tokens||{},tokens=Number(usage.input_tokens||0)+Number(usage.output_tokens||0);state.log.unshift({prompt,at:new Date().toISOString(),tokens,token_usage:usage,kind:'prompt',result:data.summary||'Applied'});state.log=state.log.slice(0,100);localStorage.setItem('plovane-prompt-history',JSON.stringify(state.log));$('#token-count').textContent=`${state.log.reduce((n,x)=>n+(x.tokens||0),0)} tokens`;await refresh();promptEvent({prompt,status:'done',text:data.summary||'Done.',commands:data.commands||[],run_id:runId});toast(data.status==='unchanged'?(data.summary||'Nothing to change on the board.'):`${data.summary||'Done.'} (⌘Z undoes it)`)}
  async function applyPromptPlan(runId,confirm=false){const pending=state.pendingPrompts?.[runId];if($('#modal').open)$('#modal').close();if(!pending){toast('That change was already applied, or is too old to confirm. Ask again if you still want it.',true);return}if(pending.running)return;pending.running=true;try{const data=await request('prompt/run',{method:'POST',body:JSON.stringify({run_id:runId,confirm:true})});delete state.pendingPrompts[runId];await promptDone(pending.prompt,data,runId)}catch(error){pending.running=false;promptEvent({prompt:pending.prompt,status:'error',text:error.message});toast(error.message,true)}}
  function applyLayout(){const root=document.documentElement;root.style.setProperty('--sidebar-width',`${layout.sideWidth}px`);root.style.setProperty('--sidebar-visible-width',`${layout.sideOpen?layout.sideWidth:0}px`);root.style.setProperty('--prompt-height',`${layout.bottomOpen?layout.bottomHeight:0}px`);root.style.setProperty('--corner-overlap',`${layout.sideOpen&&layout.bottomOpen?layout.overlap:0}px`);$('#sidebar').classList.toggle('collapsed',!layout.sideOpen);$('.prompt-dock').classList.toggle('closed',!layout.bottomOpen);const reopen=$('#prompt-reopen');if(reopen)reopen.hidden=layout.bottomOpen;if(!layout.bottomOpen){$('#cli-panel').classList.remove('open');$('.prompt-dock').classList.remove('cli-open');document.body.classList.remove('cli-open');const button=$('[data-action="toggle-cli"]');button.classList.remove('active');button.setAttribute('aria-expanded','false')}localStorage.setItem('plovane-whiteboard-layout',JSON.stringify(layout))}
  function toggleSide(){layout.sideOpen=!layout.sideOpen;applyLayout()}
  function toggleBottom(){layout.bottomOpen=!layout.bottomOpen;applyLayout()}
  function setTheme(theme){document.body.dataset.theme=theme;localStorage.setItem('plovane-theme',theme);updateGrid()}
  const accents={red:['#D94A4A','#FCE8E6'],white:['#B7BDC8','#F2F3F5'],orange:['#E77928','#FFF0E3'],yellow:['#FCCE03','#FFF6CC'],green:['#25845F','#E7F5ED'],blue:['#397BD1','#E8F1FE'],purple:['#7357E8','#F0EDFF'],tan:['#A87845','#F5EBDD']};
  function setAccent(name){const colors=accents[name]||accents.purple;document.documentElement.style.setProperty('--accent',colors[0]);document.documentElement.style.setProperty('--accent-soft',colors[1]);localStorage.setItem('plovane-accent',name)}
  function openSettings(){const dark=document.body.dataset.theme==='dark',selected=localStorage.getItem('plovane-accent')||'purple';openModal('Settings',`<button class="library-link" data-action="connections">AI providers and API keys…</button><label class="settings-row" for="theme-toggle"><span><b>Dark mode</b><br><small>Use a darker whiteboard appearance.</small></span><input class="theme-switch" id="theme-toggle" type="checkbox" ${dark?'checked':''}></label><div class="settings-section"><b>Theme color</b><small>Choose your accent color.</small><div class="theme-colors">${Object.entries(accents).map(([name,colors])=>`<button class="theme-color ${selected===name?'selected':''}" type="button" data-theme-color="${name}" aria-pressed="${selected===name}" title="${name[0].toUpperCase()+name.slice(1)}"><span style="--swatch:${colors[0]}"></span>${name[0].toUpperCase()+name.slice(1)}</button>`).join('')}</div></div><div class="settings-section"><b>Grid</b><label class="settings-row" for="grid-toggle"><span>Show grid</span><input class="theme-switch" id="grid-toggle" type="checkbox" ${preferences.gridVisible?'checked':''}></label><label class="settings-control">Spacing <output>${preferences.gridSpacing}px</output><input id="grid-spacing" type="range" min="12" max="36" step="2" value="${preferences.gridSpacing}"></label><label class="settings-control">Contrast <output>${Math.round(preferences.gridContrast*100)}%</output><input id="grid-contrast" type="range" min="25" max="100" step="5" value="${Math.round(preferences.gridContrast*100)}"></label></div><div class="settings-section"><b>Canvas behavior</b><label class="settings-control">Zoom sensitivity <output>${Math.round(preferences.zoomSensitivity*100)}%</output><input id="zoom-sensitivity" type="range" min="50" max="200" step="10" value="${Math.round(preferences.zoomSensitivity*100)}"></label><label class="settings-control">Pan gesture<select id="pan-mode"><option value="drag" ${preferences.panMode==='drag'?'selected':''}>Drag canvas</option><option value="space" ${preferences.panMode==='space'?'selected':''}>Space + drag</option></select></label></div><div class="settings-section"><b>Code display</b><label class="settings-control">Font size <output>${preferences.codeFontSize}px</output><input id="code-font-size" type="range" min="10" max="20" step="1" value="${preferences.codeFontSize}"></label><label class="settings-control">Syntax theme<select id="code-theme"><option value="auto" ${preferences.codeTheme==='auto'?'selected':''}>Match appearance</option><option value="light" ${preferences.codeTheme==='light'?'selected':''}>Light</option><option value="dark" ${preferences.codeTheme==='dark'?'selected':''}>Dark</option></select></label></div>`,'')}
  function bottomResizeBounds(){const header=$('.topbar').getBoundingClientRect().height,chat=parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--chat-h'))||0,available=Math.max(0,innerHeight-header-chat),min=Math.min(PROMPT_MIN,Math.max(80,available*.45)),canvasMin=Math.min(220,Math.max(0,available-min));return{min,max:Math.max(min,available-canvasMin)}}
  function bindBottomResize(handle){let drag=null;const stop=e=>{if(!drag||(e?.pointerId!=null&&e.pointerId!==drag.id))return;drag=null;window.removeEventListener('pointermove',move,true);window.removeEventListener('pointerup',stop,true);window.removeEventListener('pointercancel',stop,true);window.removeEventListener('blur',stop);document.removeEventListener('visibilitychange',onVisibility)};const move=e=>{if(!drag||e.pointerId!==drag.id)return;drag.lastY=e.clientY;const bounds=bottomResizeBounds();layout.bottomOpen=true;layout.bottomHeight=Math.max(bounds.min,Math.min(bounds.max,drag.height+drag.y-e.clientY));applyLayout()};const onVisibility=()=>{if(document.hidden)stop()};const resize=()=>{const height=bottomResizeBounds(),next=Math.max(height.min,Math.min(height.max,layout.bottomHeight));if(next!==layout.bottomHeight){layout.bottomHeight=next;if(drag){drag.height=next;drag.y=drag.lastY}applyLayout()}};handle.addEventListener('pointerdown',e=>{if(e.button!==0)return;e.preventDefault();e.stopPropagation();drag={id:e.pointerId,y:e.clientY,lastY:e.clientY,height:layout.bottomHeight};try{handle.setPointerCapture(e.pointerId)}catch(_){}window.addEventListener('pointermove',move,true);window.addEventListener('pointerup',stop,true);window.addEventListener('pointercancel',stop,true);window.addEventListener('blur',stop);document.addEventListener('visibilitychange',onVisibility)});window.addEventListener('resize',resize);new ResizeObserver(resize).observe($('.workspace'));resize()}
  function bindPanelResize(handle,kind){if(kind==='bottom'){bindBottomResize(handle);return}let start=null;handle.addEventListener('pointerdown',e=>{e.preventDefault();e.stopPropagation();start={x:e.clientX,y:e.clientY,width:layout.sideWidth,height:layout.bottomHeight,overlap:layout.overlap};handle.setPointerCapture(e.pointerId)});handle.addEventListener('pointermove',e=>{if(!start)return;if(kind==='side'){const width=start.width+e.clientX-start.x;if(width<80){layout.sideOpen=false}else{layout.sideOpen=true;layout.sideWidth=Math.max(180,Math.min(440,width))}}else{layout.overlap=Math.max(0,Math.min(180,start.overlap+start.x-e.clientX))}applyLayout()});const stop=()=>{start=null};handle.addEventListener('pointerup',stop);handle.addEventListener('pointercancel',stop)}
  bindPanelResize($('#side-resize'),'side');bindPanelResize($('#bottom-resize'),'bottom');bindPanelResize($('#corner-resize'),'corner');applyLayout();setTheme(localStorage.getItem('plovane-theme')||'light');setAccent(localStorage.getItem('plovane-accent')||'purple');applyCodePreferences();$('#workspace-name').textContent=localStorage.getItem('plovane-workspace-name')||'Workspace';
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
   * Date: 2026-12-23
   */
  function saveSnapshot(){return askText('Save a snapshot',{label:'Name',value:`snapshot ${stamp()}`,ok:'Save',note:'Saves how the board looks now, under this name.',run:async name=>{const taken=await request('command',{method:'POST',body:JSON.stringify({command:`/snapshot ${quoteArg(name)} --restore`,dry_run:true})}).then(()=>true,e=>{if(e.code==='NOT_FOUND')return false;if(e.code)return true;throw e});return taken?`There is already a snapshot called “${name}”. Choose another name to keep both.`:commandProblem(`/snapshot ${quoteArg(name)}`)}})}
  /**
   * Input: id (string)
   * Output: Promise<string | null>
   * Processing: Ask for a block's new name. A folder or file is renamed on disk and a function in the code, so the dialog says what will change before it happens.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function renameBlock(id){const b=boardBlocks()[id];if(!b)return Promise.resolve(null);const path=['file','folder'].includes(b.kind)&&b.path?b.path.replace(/^\/+|\/+$/g,''):'',inCode=['function','class'].includes(b.kind)&&!!(b.meta?.file||b.path);
    const note=path?name=>`This renames the ${b.kind} on disk: ${path} becomes ${[...path.split('/').slice(0,-1),name||'…'].join('/')}, and every import that points at it is rewritten in your other files. ⌘Z undoes all of it.`:inCode?`This renames the ${b.kind} in your code too, everywhere it is used. ⌘Z undoes all of it.`:'';
    return askText(path?`Rename ${path}?`:'Rename block',{label:'New name',value:b.name||'',ok:path?`Rename the ${b.kind} and fix imports`:inCode?'Rename in the code':'Rename',note,run:name=>name===b.name?'':commandProblem(`/block rename ${quoteArg(id)} ${quoteArg(name)}`)})}
  function menuClick(action){if(action==='toggle-cli'){const panel=$('#cli-panel'),open=!panel.classList.contains('open'),button=$('[data-action="toggle-cli"]');panel.classList.toggle('open',open);$('.prompt-dock').classList.toggle('cli-open',open);document.body.classList.toggle('cli-open',open);button.classList.toggle('active',open);button.setAttribute('aria-expanded',String(open));if(open)$('#cli-panel iframe').contentWindow.postMessage({type:'plovane-cli-focus'},location.origin)}else if(action==='home'){if(window.plovaneDesktop?.goHome)window.plovaneDesktop.goHome().catch(error=>toast(error.message,true));else toast('Home page opens inside the Plovane desktop app.',true)}else if(action==='undo'||action==='redo')history(action);else if(action==='zoom-in')zoomAt(state.scale*1.18);else if(action==='zoom-out')zoomAt(state.scale/1.18);else if(action==='fit')fit(true);else if(action==='toggle-sidebar')toggleSide();else if(action==='toggle-bottom-bar')toggleBottom();else if(action==='settings')openSettings();else if(action==='edit-workspace-name'){const current=$('#workspace-name').textContent,save=value=>{if(value){$('#workspace-name').textContent=value;localStorage.setItem('plovane-workspace-name',value)}};askText('Workspace name',{value:current,ok:'Save'}).then(save)}else if(action==='close-modal')$('#modal').close();else if(action==='snapshot'||action==='save')saveSnapshot();else if(action==='import')runCommand('/project import');else if(action==='new-file')askText('New file',{label:'Path in the project',value:'src/new_module.py',ok:'Create',run:path=>commandProblem(`/file create ${quoteArg(path)}`)});else if(action==='github')showGit();else if(action==='human-edit')askText('Record a hand edit',{label:'What did you change?',value:'Manual edit',ok:'Record'}).then(note=>note&&runCommand(`/snapshot "human edit ${stamp()}: ${note.replaceAll('"','\'')}"`));else if(action==='commands'||action==='command-list')showCommands();else if(action==='history')showHistory();else if(action==='shortcuts')openModal('Keyboard shortcuts','<div class="row">Enter · Run prompt</div><div class="row">/ · Browse slash commands</div><div class="row">/filetree · Toggle the file tree sidebar (closed by default)</div><div class="row">/whiteboards · Open Mission Control</div><div class="row">⌃⇧ Space · Toggle Mission Control (all whiteboards)</div><div class="row">⌘ Z · Undo</div><div class="row">⇧ ⌘ Z · Redo</div><div class="row">Scroll · Zoom canvas</div><div class="row">Drag canvas · Pan</div><div class="row">Drag a block\'s title bar · Move it into a folder or service (moves the file too)</div><div class="row">Drag a block\'s edge dot · Connect it to another block</div>','HELP');else if(action==='about')openModal('Plovane Whiteboard','<p>An agentic coding workspace. Verified library code, the project graph, and your prompts meet on one infinite canvas.</p>','ABOUT');else if(action==='attach')showAttach();else if(action==='sidebar-menu')openModal('Workspace options','<button data-command="/project import">Import existing project</button> &nbsp; <button data-command="/history">View project history</button>','WORKSPACE');else if(action==='connect'&&state.selected){const from=state.selected;askText('Connect to a block',{label:'Name or id of the other block',ok:'Connect',run:to=>commandProblem(`/connect ${quoteArg(from)} -> ${quoteArg(to)} --type api`)})}else if(action==='edit'&&state.selected)renameBlock(state.selected);else if(action==='info'&&state.selected)openBlock(state.selected);else if(action==='open-code'&&state.selected)showCode(state.selected)}
  function showCommands(){const list=state.commands;openModal('Slash commands',list.length?list.map(c=>`<div class="row"><code>${esc(c.command)}</code> <span class="muted">${esc(c.summary||'')}</span><br><button data-run-example="${esc(c.example||c.command)}">${esc(c.example||c.command)}</button></div>`).join(''):'<p>Connect to the whiteboard backend to load its full command reference.</p>','COMMAND REFERENCE')}
  async function showHistory(){try{const result=await request('log?last=100'),entries=result.entries||[];const rows=entries.map(x=>({prompt:x.args?.prompt||x.op||'Operation',tokens:x.args?.token_usage?.input_tokens||0,at:x.at,kind:x.op==='prompt.provenance'?'Prompt':'operation'}));const all=[...state.log,...rows].sort((a,b)=>new Date(b.at||0)-new Date(a.at||0));openModal('Project history',all.map(x=>`<div class="row"><b>${x.kind==='human'?'Human edit':x.kind==='operation'?'Backend operation':'Prompt'}</b> · ${esc(x.tokens||0)} tokens<br>${esc(x.prompt||'')}<br><span class="muted">${x.at?new Date(x.at).toLocaleString():''}</span></div>`).join('')||'<p>No project changes recorded yet.</p>','SERVER HISTORY')}catch(error){toast(error.message,true)}}
  function handleAction(node){if(extraAction(node))return;if(node.dataset.action==='confirm-prompt-plan')applyPromptPlan(node.dataset.planId,true);else if(node.dataset.action==='confirm-command'||node.dataset.action==='apply-compile'){const command=node.dataset.command,input=$('#prompt-input');$('#modal').close();runCommand(command,true).then(ok=>{if(ok&&input.value.trim()===command){input.value='';resizePrompt()}})}else if(node.dataset.command)runCommand(node.dataset.command);else if(node.dataset.action)menuClick(node.dataset.action);else if(node.dataset.runExample)runCommand(node.dataset.runExample)}
  function resizePrompt(){const t=$('#prompt-input');t.style.height='auto';t.style.height=`${Math.min(78,t.scrollHeight)}px`}
  /**
   * Input: none (reads the prompt input)
   * Output: none (fills the command list and places it on top of the prompt box)
   * Processing: Commands matching what is typed; while a command's arguments are being typed that command and its summary stay listed (not a library search), and the list sits on the prompt box wherever the dock is.
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function autocomplete(){const input=$('#prompt-input'),box=$('#autocomplete'),v=input.value;if(!v.startsWith('/')){box.hidden=true;return}const groupAliases={blocks:'block',endpoints:'endpoint',layers:'layer',agents:'agent',services:'service',files:'file',folders:'folder',arrows:'arrow',templates:'template',connections:'connection'};const normalize=value=>{const [head,...tail]=value.toLowerCase().split(/\s+/);return [`/${groupAliases[head.slice(1)]||head.slice(1)}`,...tail].join(' ')};const q=normalize(v);const isGroupQuery=[...Object.keys(groupAliases),...Object.values(groupAliases)].includes(q.slice(1));const limit=isGroupQuery?30:9;const typing=state.commands.filter(c=>q.startsWith(normalize(c.command)+' ')).sort((x,y)=>y.command.length-x.command.length).slice(0,1);const list=typing.length?typing:state.commands.filter(c=>normalize(c.command).startsWith(q)||c.command.toLowerCase().includes(v.toLowerCase())||c.summary?.toLowerCase().includes(v.toLowerCase())).slice(0,limit);box.innerHTML=(list.length?list.map(c=>`<button data-example="${esc(typing.length?v:(c.example||c.command))}"><span>${esc(c.command)} <small>${esc(c.summary||'')}</small></span><small>↵</small></button>`):[`/rank "${esc(v.slice(1))}" --k 5`].map(c=>`<button data-example="${esc(c)}"><span>${esc(c)} <small>Search verified library</small></span><small>↵</small></button>`)).join('');const anchor=$('.prompt-box')?.getBoundingClientRect();if(anchor?.width){box.style.left=`${Math.round(anchor.left)}px`;box.style.bottom=`${Math.round(innerHeight-anchor.top+6)}px`;box.style.width=`${Math.round(Math.min(anchor.width,560))}px`}box.hidden=false;$$('button',box).forEach(b=>b.onclick=()=>{input.value=b.dataset.example;box.hidden=true;input.focus()})}
  function closeMenus(){ $$('.menu-wrap').forEach(w=>{w.classList.remove('open');$('.menu-trigger',w).setAttribute('aria-expanded','false')}) }
  function openMenu(wrap){closeMenus();wrap.classList.add('open');$('.menu-trigger',wrap).setAttribute('aria-expanded','true')}
  document.addEventListener('click',e=>{const trigger=e.target.closest('.menu-trigger');if(trigger){const wrap=trigger.closest('.menu-wrap');if(wrap.classList.contains('open'))closeMenus();else openMenu(wrap);return}if(!e.target.closest('.menu-wrap')||e.target.closest('.menu-pop button'))closeMenus();const tab=e.target.closest('.side-tab');if(tab)setTab(tab.dataset.tab);const action=e.target.closest('[data-action],[data-command],[data-run-example]');if(action?.matches('a[href="#"]'))e.preventDefault();if(action)handleAction(action);if(e.target.id==='canvas-viewport'||e.target.id==='connections'||e.target.id==='blocks'){hidePopup();state.selected=null;render()}});
  // The command list belongs to the prompt box: pressing or focusing anything else closes it, whatever that click does next.
  for(const kind of ['pointerdown','focusin'])document.addEventListener(kind,e=>{const box=$('#autocomplete');if(!box.hidden&&!e.target.closest?.('#autocomplete,.prompt-box'))box.hidden=true},true);
  document.addEventListener('change',e=>{if(e.target.id==='theme-toggle')setTheme(e.target.checked?'dark':'light')});
  $('#modal').addEventListener('click',e=>{if(e.target===$('#modal'))$('#modal').close()});
  $('#modal-body').addEventListener('input',e=>{const id=e.target.id;if(id==='grid-spacing'){preferences.gridSpacing=Number(e.target.value);e.target.previousElementSibling.value=`${preferences.gridSpacing}px`;updateGrid()}else if(id==='grid-contrast'){preferences.gridContrast=Number(e.target.value)/100;e.target.previousElementSibling.value=`${e.target.value}%`;updateGrid()}else if(id==='zoom-sensitivity'){preferences.zoomSensitivity=Number(e.target.value)/100;e.target.previousElementSibling.value=`${e.target.value}%`}else if(id==='code-font-size'){preferences.codeFontSize=Number(e.target.value);e.target.previousElementSibling.value=`${preferences.codeFontSize}px`;applyCodePreferences()}if(['grid-spacing','grid-contrast','zoom-sensitivity','code-font-size'].includes(id))savePreferences()});
  $('#modal-body').addEventListener('change',e=>{const id=e.target.id;if(id==='grid-toggle'){preferences.gridVisible=e.target.checked;updateGrid()}else if(id==='pan-mode')preferences.panMode=e.target.value;else if(id==='code-theme'){preferences.codeTheme=e.target.value;applyCodePreferences()}if(['grid-toggle','pan-mode','code-theme'].includes(id))savePreferences()});
  $('#modal-body').addEventListener('click',e=>{const button=e.target.closest('[data-theme-color]');if(!button)return;setAccent(button.dataset.themeColor);$$('[data-theme-color]',$('#modal-body')).forEach(item=>{const selected=item===button;item.classList.toggle('selected',selected);item.setAttribute('aria-pressed',String(selected))})});
  $$('.menu-wrap').forEach(wrap=>wrap.addEventListener('pointerenter',()=>{
    if($$('.menu-wrap.open').length)openMenu(wrap)
  }));
  document.addEventListener('keydown',e=>{if(e.key==='Escape')closeMenus()});
  const workspaceName=$('#workspace-name');workspaceName.addEventListener('blur',()=>{const value=workspaceName.textContent.trim()||projectName();workspaceName.textContent=value;if(value===projectName())localStorage.removeItem('plovane-workspace-name');else localStorage.setItem('plovane-workspace-name',value)});workspaceName.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();workspaceName.blur()}if(e.key==='Escape'){workspaceName.textContent=localStorage.getItem('plovane-workspace-name')||projectName();workspaceName.blur()}});
  $('#send-prompt').onclick=submitPrompt;$('#prompt-input').addEventListener('input',()=>{resizePrompt();autocomplete()});$('#prompt-input').addEventListener('keydown',e=>{const box=$('#autocomplete'),rows=box.hidden?[]:$$('button',box),at=rows.findIndex(b=>b.classList.contains('active'));
    if(rows.length&&(e.key==='ArrowDown'||e.key==='ArrowUp')){e.preventDefault();const next=at<0?(e.key==='ArrowDown'?0:rows.length-1):(at+(e.key==='ArrowDown'?1:-1)+rows.length)%rows.length;rows.forEach((b,i)=>b.classList.toggle('active',i===next));rows[next].scrollIntoView({block:'nearest'});return}
    if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();const typed=e.target.value.trim(),known=/^\/(filetree|whiteboards?|history)$/i.test(typed)||state.commands.some(c=>c.command.toLowerCase()===typed.toLowerCase()),pick=rows[at]||(/^\/\S*$/.test(typed)&&!known?rows.find(b=>!b.classList.contains('dc-suggest')):null);if(pick)pick.click();else submitPrompt()}
    if(e.key==='Escape')box.hidden=true});$('#autocomplete').onclick=e=>{const b=e.target.closest('[data-example]');if(b){$('#prompt-input').value=b.dataset.example;$('#autocomplete').hidden=true;$('#prompt-input').focus()}};
  const viewport=$('#canvas-viewport');viewport.addEventListener('wheel',e=>{e.preventDefault();
    // The scroll that opened a file keeps coming for a moment; drop it so the code stays put until the next gesture.
    const now=performance.now(),same=now-nest.wheelAt<180;nest.wheelAt=now;if(nest.hold&&same&&e.deltaY<=0)return;nest.hold=false;
    state.fitted=false;const r=viewport.getBoundingClientRect(),top=focusEntry();if(top.leaf&&!e.ctrlKey&&!e.metaKey){nest.target=null;state.x-=e.deltaX;state.y-=e.deltaY;clampLeaf(state);applyCamera();return}zoomAt(state.scale*Math.exp(-e.deltaY*(e.ctrlKey?.01:.0015)*preferences.zoomSensitivity),e.clientX-r.left,e.clientY-r.top)},{passive:false});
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
  function miniGo(e){const m=nest.mini,box=$('.mini-inner').getBoundingClientRect(),top=focusEntry(),v=viewSize();if(!m?.k)return;const x=Math.max(0,Math.min(top.w,(e.clientX-box.left-m.ox)/m.k)),y=Math.max(0,Math.min(top.h,(e.clientY-box.top-m.oy)/m.k));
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
  let escapedLayer=false;window.addEventListener('keydown',e=>{if(e.key==='Escape')escapedLayer=layerOpen()},true);
  /**
   * Input: e (KeyboardEvent)
   * Output: void
   * Processing: The board's shortcuts. They never act while the person types in a field or a dialog or sheet is open.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function boardKey(e){const editing=isEditing(e.target),mod=e.metaKey||e.ctrlKey,mission=$('#mission-control');
    if(e.code==='Space'&&e.ctrlKey&&e.shiftKey&&!editing){e.preventDefault();mission.hidden?openMissionControl():closeMissionControl();return}
    if(e.key==='Escape'){if($('dialog[open]'))return;if(!mission.hidden){closeMissionControl();return}if(escapedLayer){window.PlovaneLibrary?.close();$$('.connect-pick,.grant-pop').forEach(n=>n.remove());return}if(!editing&&$('#code-editor').hidden&&leave())fit(true);return}
    if(editing||layerOpen())return;
    if(e.code==='Space'){spacePressed=true;if(preferences.panMode==='space'&&!e.target.closest?.('button,[role=button],a'))e.preventDefault()}
    else if(mod&&e.key.toLowerCase()==='z'){e.preventDefault();history(e.shiftKey?'redo':'undo')}
    else if(e.key==='/'&&!mod){e.preventDefault();if(!layout.bottomOpen){layout.bottomOpen=true;applyLayout()}const input=$('#prompt-input');input.focus();if(!input.value.trim()){input.value='/';input.dispatchEvent(new Event('input'))}}}
  window.addEventListener('keydown',boardKey);window.addEventListener('keyup',e=>{if(e.code==='Space')spacePressed=false});
  state.log=[].concat(store('plovane-prompt-history',[])).filter(x=>x&&typeof x==='object').slice(0,100);$('#token-count').textContent=`${state.log.reduce((n,x)=>n+(x.tokens||0),0)} tokens`;
  /* ---- Browser Back and Forward ----
   * Each zoom level is one entry in the browser's history, so Back goes up a level and Forward goes in again.
   * `up` is how many entries just before this one are its own parents: going up in the page walks back over
   * them instead of adding entries, so Back and the Up button never disagree. */
  const nav={last:null,up:0,timer:0,ours:0,applying:0};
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
   * Processing: After a redraw, record the level shown once it has settled (a zoom can pass several levels, and switching boards draws twice).
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function notePlace(){clearTimeout(nav.timer);if(!nav.applying)nav.timer=setTimeout(recordPlace,200)}
  /**
   * Input: none
   * Output: void
   * Processing: Add a history entry for each level entered, or step back over the entries of the levels left.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function recordPlace(){if(nav.applying||nav.ours||!state.data)return;const was=nav.last,now=herePlace(),save=(how,place)=>window.history[how]({plovane:{...place,up:nav.up}},'');nav.last=now;
    if(!was){nav.up=0;save('replaceState',now);return}
    const board=was.plo===now.plo&&was.sub===now.sub;let same=0;while(board&&same<was.path.length&&was.path[same]===now.path[same])same++;
    if(board&&same===was.path.length&&same===now.path.length)return;
    if(board&&same===now.path.length&&was.path.length-same<=nav.up){nav.ours=Date.now();window.history.go(same-was.path.length);setTimeout(()=>{nav.ours=0},1000);return}
    const deeper=board&&same===was.path.length;for(let n=Math.min(now.path.length,same+1);n<=now.path.length;n++){nav.up=deeper||n>same+1?nav.up+1:0;save('pushState',{...now,path:now.path.slice(0,n)})}}
  /**
   * Input: place ({plo, sub, path, up})
   * Output: Promise<void>
   * Processing: Show a recorded place again: its whiteboard, then each block zoomed into that still exists. Anything covering the board closes, so the change is seen.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function goToPlace(place){const turn=nav.applying=Date.now()+Math.random();clearTimeout(nav.timer);if($('#modal').open)$('#modal').close();if(!$('#mission-control').hidden)closeMissionControl();closeDiagram();if(window.PlovaneWorkbench?.shown)window.PlovaneWorkbench.show(false);
    if(place.plo!==tabs.active&&tabs.all.includes(place.plo))await switchPlo(place.plo);if(turn!==nav.applying)return;
    if(place.sub!==boards.active&&boards.list.some(b=>b.id===place.sub))switchBoard(place.sub,{animate:false});
    hidePopup();state.selected=null;nest.target=null;nest.stack=nest.stack.slice(0,1);focusEntry();
    const all=boardBlocks(),inside=(id,top)=>{if(top==null)return true;for(let b=all[id],n=0;b&&n<40;b=all[b.parent],n++)if(b.parent===top)return true;return false};
    // A card in a group is entered straight from the board, so a level need not be a direct child of the one before it.
    for(const [n,id] of (place.path||[]).entries()){if(!all[id]||!enterable(id)||!inside(id,focusEntry().id))break;nest.stack.push({id,w:FRAME_W,h:place.heights?.[n]||focusEntry().h})}
    render();fit();fadeIn();clearTimeout(nav.timer);nav.applying=0;nav.last=herePlace();nav.up=place.up||0;window.history.replaceState({plovane:{...nav.last,up:nav.up}},'')}
  window.addEventListener('popstate',e=>{const place=e.state?.plovane;if(nav.ours){nav.ours=0;nav.up=place?.up||0;notePlace();return}if(place&&state.data)goToPlace(place)});
  (async()=>{try{state.commands=(await request('commands')).commands||[]}catch(_){}await loadBoards();await refresh();fit();const back=performance.getEntriesByType?.('navigation')[0]?.type==='back_forward'&&window.history.state?.plovane;if(back&&state.online)await goToPlace(back);if(state.online){connectEvents();loadProviders()}})();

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
   * Processing: Put the real project name in the top bar and workspace heading.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function showProject(){const name=projectName();$('.project-name').textContent=name;$('.project-name').title=state.data?.project||'';if(!localStorage.getItem('plovane-workspace-name'))$('#workspace-name').textContent=name;$('.github-card small').textContent=name}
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
   * Processing: Subscribe to the server's live events; redraw on every change, whoever made it. An undo or redo does not say which files it restored, so all shown code is read again.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function connectEvents(){if(!window.EventSource||connectEvents.source)return;const source=connectEvents.source=new EventSource(`${API}/events${TOKEN?`?token=${encodeURIComponent(TOKEN)}`:''}`);
    const schedule=()=>{clearTimeout(refreshTimer);refreshTimer=setTimeout(refresh,120)};
    // One stream for the whole page: every module listens for "plovane:event" instead of opening its own.
    ['change','external','agent','live','task'].forEach(kind=>source.addEventListener(kind,ev=>{try{document.dispatchEvent(new CustomEvent('plovane:event',{detail:{kind,...JSON.parse(ev.data)}}))}catch(_){}}));
    source.addEventListener('hello',()=>{state.live=true;liveStatus('● Live','on');if(!state.online)schedule()});
    source.addEventListener('change',ev=>{const e=JSON.parse(ev.data);pushActivity(e);if(e.op==='board.new'||e.op==='board.make')loadBoards();if(e.board&&e.board!==tabs.active&&!e.changes?.agents){if(e.actor&&e.actor!=='user')toast(`${e.actor} in ${boardLabel(e.board)}: ${e.command||e.op}`);return}if(/^history\./.test(e.op||''))nest.code={};(e.changes?.files||[]).forEach(f=>delete nest.code[f]);const b=e.changes?.blocks||{};[...(b.added||[]),...(b.changed||[])].forEach(id=>flashIds.add(id));if(e.actor&&e.actor!=='user')toast(`${e.actor}: ${e.command||e.op}`);schedule()});
    source.addEventListener('external',ev=>{const e=JSON.parse(ev.data);pushActivity(e);loadBoards();if(e.board&&e.board!==tabs.active&&e.board!==MAIN_BOARD)return;nest.code={};schedule()});
    source.addEventListener('agent',ev=>agentEvent(JSON.parse(ev.data)));
    source.onerror=()=>{state.live=false;liveStatus('○ Reconnecting…','off');if(source.readyState===2)connectEvents.source=null}}
  /**
   * Input: event (object)
   * Output: void
   * Processing: Track an AI run's progress from its live events.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function agentEvent(e){if(e.run){const r=runs[e.run]||(runs[e.run]={id:e.run,agent:e.actor,status:'running',steps:0});if(e.type==='started')Object.assign(r,{provider:e.provider,model:e.model,prompt:e.prompt});if(e.type==='command')r.steps+=1;if(e.type==='finished'){r.status=e.status;toast(`${e.actor} ${e.status==='done'?'finished':e.status}${e.error?`: ${e.error}`:''}`,e.status==='error')}}if(e.type!=='tool')pushActivity(e);if(state.tab==='agents'&&state.data)renderSidebar()}
  /**
   * Input: e (object)
   * Output: string
   * Processing: One activity feed row.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function activityRow(e){const who=e.actor||'another process',time=e.at?new Date(e.at).toLocaleTimeString():'';let what;if(e.kind==='external')what='Board changed outside this window';else if(e.kind==='agent'){what=e.type==='started'?`Started (${esc(providerLabel(e.provider))}): ${esc(e.prompt||'')}`:e.type==='thought'?esc(e.text||''):e.type==='command'?`${e.ok?'✓':'✗'} <code>${esc(e.command||'')}</code>${e.error?` <span class="muted">${esc(e.error)}</span>`:''}`:e.type==='finished'?`Finished · ${esc(e.status)}${e.summary?` · ${esc(e.summary)}`:''}${e.error?` · ${esc(e.error)}`:''}`:e.type==='token'?`API token issued for ${esc(e.agent)}`:esc(e.type||'')}else what=`<code>${esc(e.command||e.op||'')}</code>`;return `<div class="activity-row ${e.actor&&e.actor!=='user'?'by-agent':''}"><div><b>${esc(who)}</b><span class="muted"> · ${esc(time)}</span></div><div>${what}</div></div>`}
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
   * Input: none
   * Output: Promise<void>
   * Processing: The AI run dialog: pick Claude, DeepSeek or OpenAI, the access, and the task.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  async function showRunDialog(){await loadProviders();const chosen=$('#provider-select')?.value||'anthropic',task=state.runTask||$('#prompt-input').value.trim();state.runTask='';openModal('Let an AI build on the whiteboard',`<label class="settings-control">Provider<select id="run-provider">${providerList.filter(p=>!p.own).map(p=>`<option value="${esc(p.provider)}" ${p.provider===chosen?'selected':''}>${esc(p.label)} · ${esc(p.model)}${p.configured?'':' (no key — add one first)'}</option>`).join('')}</select></label>${agentNames().length?`<label class="settings-control">Agent<select id="run-agent">${agentNames().map(n=>`<option value="${esc(n)}">${esc(n)}</option>`).join('')}</select></label>`:'<div class="row">You need an agent for this, and there are none yet. Add one now; your task is kept for when you come back.</div>'}<label class="settings-control">Access<select id="run-access"><option value="read-write">Read and write the whole project</option><option value="read">Read only</option><option value="existing">Keep the agent's current access</option></select></label><label class="settings-control">Task<textarea id="run-task" rows="4" placeholder="Add a payments service with a POST /charge endpoint and connect it to orders">${esc(task)}</textarea></label><div class="modal-actions"><button class="secondary" data-action="connections">API keys…</button><button class="secondary" data-action="close-modal">Cancel</button>${agentNames().length?'<button data-action="ai-run-start">Start</button>':'<button data-action="agent-new">Add an agent…</button>'}</div>`,'AI AGENT')}
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Start the AI run from the dialog and switch to the activity feed. Start works once until the server answers, so a double-click never starts two runs.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function startRun(){const task=$('#run-task').value.trim();if(!task){toast('Describe the task first.',true);return}const provider=$('#run-provider').value,agent=$('#run-agent')?.value;if(!agent){toast('Add an agent first.',true);return}if(startRun.sending)return;startRun.sending=true;const button=$('[data-action="ai-run-start"]');if(button)button.disabled=true;try{const run=await request('agent/run',{method:'POST',body:JSON.stringify({prompt:task,provider,agent,access:$('#run-access').value})});runs[run.id]={id:run.id,agent:run.agent,provider:run.provider,status:'running',steps:0,prompt:run.prompt};$('#modal').close();$('#prompt-input').value='';setTab('activity');toast(`${run.agent} is working with ${providerLabel(run.provider)}.`)}catch(e){toast(e.message,true)}finally{startRun.sending=false;if(button)button.disabled=false}}
  /**
   * Input: agent (string)
   * Output: void
   * Processing: The access dialog for one agent: folder path and mode.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function showGrant(agent){const a=(state.data.board.agents||{})[agent]||{};openModal(`Access for ${agent}`,`<p class="muted">Current: ${esc(grantsText(a))}. The most specific folder wins, so "none" on a subfolder blocks it.</p><label class="settings-control">Folder<input id="grant-path" value="." autocomplete="off"></label><label class="settings-control">Access<select id="grant-mode"><option value="read-write">Read and write</option><option value="read">Read only</option><option value="none">No access</option></select></label><div class="modal-actions"><button class="secondary" data-action="close-modal">Cancel</button><button data-action="agent-grant-apply" data-agent="${esc(agent)}">Apply</button></div>`,'AGENT ACCESS')}
  /**
   * Input: value (string)
   * Output: string
   * Processing: Quote a slash-command argument that has spaces or quotes.
   * Changed by: Claude Code
   * Date: 2026-11-09
   */
  function quoteArg(value){return /^[\w./:-]+$/.test(value)?value:`"${value.replaceAll('"','\\"')}"`}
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
  function renderTabs(){const box=$('#board-tabs');if(!box)return;const fixed=[MAIN_BOARD,...(tabs.all.includes(FILE_EXPLORER)?[FILE_EXPLORER]:[])],others=tabs.all.filter(f=>!fixed.includes(f));
    const shown=tabs.expanded?[...fixed,...others]:[...fixed,...(fixed.includes(tabs.active)?[]:[tabs.active])];
    box.innerHTML=shown.map(f=>`<span class="board-tab ${f===tabs.active?'active':''} ${f===MAIN_BOARD?'main':''} ${f===FILE_EXPLORER?'explorer':''}" role="tab" aria-selected="${f===tabs.active}"><button data-action="board-tab" data-board="${esc(f)}" title="${esc(f)}">${esc(boardLabel(f))}</button></span>`).join('')
      +(others.length?`<button class="board-tab-arrow ${tabs.expanded?'open':''}" data-action="board-arrow" aria-expanded="${tabs.expanded}" title="${tabs.expanded?'Hide the other whiteboards':`Show the other whiteboards (${others.length})`}" aria-label="${tabs.expanded?'Hide':'Show'} the other whiteboards">${tabs.expanded?'‹':'›'}${tabs.expanded?'':`<span>${others.length}</span>`}</button>`:'')
      +(tabs.expanded?'<button class="board-tab-add" data-action="board-open" title="Open or create a whiteboard" aria-label="Open or create a whiteboard">+</button>':'')}
  async function loadBoards(){try{tabs.all=(await request('boards')).boards||[MAIN_BOARD]}catch(_){}if(!tabs.all.includes(tabs.active))tabs.active=MAIN_BOARD;renderTabs()}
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
   * Processing: Show another whiteboard file from its top level; stay on the old one when it cannot be loaded.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function switchPlo(file){if(!file)return;closeDiagram();if($('#modal').open)$('#modal').close();if(!tabs.all.includes(file))tabs.all.push(file);hidePopup();const before=tabs.active;if(file!==MAIN_BOARD)tabs.expanded=true;tabs.active=file;renderTabs();if(!await refresh()){tabs.active=before;renderTabs();return}if(file!==before){boards.active='main';delete boards.views.main;saveBoards()}nest.stack=[];nest.code={};state.selected=null;render();fit()}
  async function openBoardMenu(){let known=[];try{known=(await request('boards')).boards||[]}catch(e){toast(e.message,true);return}tabs.all=known;const rows=known.map(f=>`<button class="board-pick ${f===tabs.active?'open':''}" data-action="board-tab" data-board="${esc(f)}"><b>${esc(boardLabel(f))}</b><small>${esc(f)}${f===MAIN_BOARD?' · main':''}${f===tabs.active?' · showing':''}</small></button>`).join('');openModal('Open a whiteboard',`<p>Each whiteboard is a .plo file in the project. The main one, whiteboard.plo, opens first; the arrow beside it shows the others. They share the project's code and agents.</p><div class="board-picks">${rows}</div><div class="modal-actions"><button class="secondary" data-action="board-import">Import a .plo file…</button><button data-action="board-new">New whiteboard…</button></div>`,'WHITEBOARDS')}
  /**
   * Input: fromMission (boolean)
   * Output: Promise<void>
   * Processing: Ask for a name, create that whiteboard and open it; a refused name stays in the dialog with the reason.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function newBoard(fromMission=false){let made='';await askText('New whiteboard',{label:'Name (saved as NAME.plo in the project)',value:'designs/new',ok:'Create',run:async name=>{const data=await request('command',{method:'POST',body:JSON.stringify({command:`/board new ${JSON.stringify(name)}`})});made=data.result.board;return ''}});if(!made)return;try{if(fromMission)closeMissionControl();await switchPlo(made);toast(`Created ${made}.`)}catch(e){toast(e.message,true)}}
  function importBoardFile(){const input=document.createElement('input');input.type='file';input.accept='.plo,.json';input.onchange=async()=>{const file=input.files[0];if(!file)return;try{const content=await file.text();const name=await askText('Import a whiteboard',{label:'Save it in the project as',value:file.name.replace(/\.(plo|json)$/,''),ok:'Import'});if(!name)return;const data=await request('op',{method:'POST',body:JSON.stringify({op:'board.new',args:{path:name.trim(),content}})});await switchPlo(data.result.board);toast(`Opened ${file.name} as ${data.result.board}.`)}catch(e){toast(e.message,true)}};input.click()}
  /**
   * Input: node (HTMLElement)
   * Output: boolean
   * Processing: Handle the agent, AI, connection, scan and template-pick buttons; true when handled. Security scan runs /security scan, whose weak spots show as badges; picking a template starts /template apply in the prompt.
   * Changed by: Claude Code
   * Date: 2026-12-21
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
    if(a==='connections'){showConnections();return true}
    if(a==='account'){showConnections();return true}
    if(a==='stop-run'){request(`agent/runs/${d.run}/stop`,{method:'POST',body:'{}'}).then(()=>toast('Stopping after the current step.')).catch(e=>toast(e.message,true));return true}
    if(a==='agent-new'){if($('#modal').open){state.runTask=$('#run-task')?.value.trim()||'';$('#modal').close()}if(window.PlovaneStudio)window.PlovaneStudio.newAgent();else{openCli('/agent add ');toast('Agents are added in the Plovane CLI: type a name and press Enter.')}return true}
    if(a==='reconnect'){reconnect();return true}
    if(a==='agent-grant'){if(window.PlovaneStudio)window.PlovaneStudio.permissions(d.agent);else showGrant(d.agent);return true}
    if(a==='agent-grant-apply'){const path=$('#grant-path').value.trim()||'.',mode=$('#grant-mode').value;$('#modal').close();runCommand(`/agent grant ${quoteArg(d.agent)} ${quoteArg(path)} --mode ${mode}`,true);return true}
    if(a==='agent-connect'){connectAgent(d.agent);return true}
    if(a==='agent-revoke'){if(confirm(`Revoke ${d.agent}'s API key? Anything using it stops working.`))request(`agents/${encodeURIComponent(d.agent)}/token`,{method:'DELETE'}).then(()=>toast(`${d.agent}'s key revoked.`)).catch(e=>toast(e.message,true));return true}
    if(a==='copy-token'){navigator.clipboard?.writeText(d.token).then(()=>toast('Key copied.'),()=>toast('Copy failed; select the key and copy it.',true));return true}
    if(a==='save-key'){const input=$(`#key-${d.provider}`),key=input?.value.trim();if(!key){toast('Paste a key first.',true);return true}request(`providers/${d.provider}/key`,{method:'POST',body:JSON.stringify({key})}).then(()=>{toast(`${providerLabel(d.provider)} connected.`);showConnections()}).catch(e=>toast(e.message,true));return true}
    if(a==='attach-path'){const input=$('#prompt-input');input.value=`${input.value.trim()} @${d.path}`.trim()+' ';$('#modal').close();input.focus();resizePrompt();return true}
    if(a==='open-code'&&d.block){showCode(d.block);return true}
    if(a==='scan'){const b=state.selected&&state.data?.board?.blocks?.[state.selected],path=b&&(b.path||b.meta?.file);runCommand(path?`/security scan ${quoteArg(path)}`:'/security scan');return true}  // weak spots show as ⚠ badges on the files
    if(a==='find-code'){askText('Find verified code',{label:'What code do you need?',value:$('#prompt-input').value.trim(),placeholder:'retry a failed request',ok:'Search'}).then(q=>q&&runCommand(`/rank ${quoteArg(q)} --k 5`));return true}
    if(a==='zoom-into'){hidePopup();flyInto(d.block||state.selected);return true}
    if(a==='zoom-up'){if(leave())fit(true);return true}
    if(a==='crumb'){closeDiagram();nest.stack=nest.stack.slice(0,Number(d.crumb)+1);state.selected=null;render();fit();fadeIn();return true}
    if(a==='switch-board'){closeDiagram();switchBoard(d.board);return true}
    if(a==='make-subboard'){const b=actionBlock();if(!b||b.kind!=='folder'){toast('Zoom into a folder first.',true);return true}const sub=createSubBoard(b);toast(`Made "${sub.name}" into a sub-whiteboard.`);switchBoard(sub.id);return true}
    if(a==='open-subboard'){switchBoard(d.board);return true}
    if(a==='mission-control'){openMissionControl();return true}
    if(a==='mission-close'){closeMissionControl();return true}
    if(a==='mission-new-board'){newBoard(true);return true}
    if(a==='mission-pick'){openBoardCard(d.plo,d.board);return true}
    if(a==='mission-delete'){if(confirm(`Delete sub-whiteboard "${(boards.list.find(b=>b.id===d.board)||{}).name||d.board}"? Its own content is removed; the folder remains.`)){deleteSubBoard(d.board);renderMissionControl()}return true}
    if(a==='generate-blocks'){hidePopup();generateBlocks(actionBlock());return true}
    if(a==='split-functions'){splitFunctions(actionBlock());return true}
    if(a==='edit-code'){hidePopup();editCode(actionBlock());return true}
    if(a==='focus-info'){const top=nest.stack[nest.stack.length-1];if(top?.id)openBlock(top.id);return true}
    if(a==='editor-save'){saveCode();return true}
    if(a==='editor-close'){closeEditor();return true}
    if(a==='service-new'){askText('New service',{label:'Name',value:'new-service',ok:'Add',run:name=>commandProblem(`/block add service ${quoteArg(name)}`)});return true}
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
   * Processing: Draw a card for every whiteboard: each .plo file in the project, then the folder sub-whiteboards kept in this browser.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function renderMissionControl(){const host=$('#mc-grid');if(!host)return;const W=300,H=180,pad=12,held=host.contains(document.activeElement)?document.activeElement.dataset.key:null;mission.blocks[tabs.active]=boardBlocks();
    const cards=[...tabs.all.map(file=>({plo:file,id:'main',name:boardLabel(file).replace(/^▤ /,''),root:null,note:file})),...boards.list.filter(b=>b.root).map(b=>({plo:b.plo||(boardBlocks()[b.root]?tabs.active:FILE_EXPLORER),id:b.id,name:b.name,root:b.root,note:'Folder sub-whiteboard'}))];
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
   * Processing: Open the whiteboard behind a card: its file first, then the folder sub-whiteboard in it.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  async function openBoardCard(plo,id){closeMissionControl();if(plo&&plo!==tabs.active){await switchPlo(plo);if(tabs.active!==plo)return}if(id!==boards.active)switchBoard(id)}
  $('#mission-control').addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&!e.ctrlKey&&e.target.classList.contains('mc-card')){e.preventDefault();e.target.click()}});
  function closeMissionControl(){const mc=$('#mission-control');mc.hidden=true;mc.setAttribute('aria-hidden','true');document.body.classList.remove('mission-open')}
  $('#mission-control').addEventListener('click',e=>{if(!e.target.closest('.mc-card'))closeMissionControl()})
  /**
   * Input: none
   * Output: Promise<boolean>
   * Processing: Put the project's real folders and files on an empty board, once per project; an empty folder gets first-step help instead.
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  // The main whiteboard starts empty: it shows what you and your AI build. The project's folders and files live on the
  // File explorer whiteboard, which the server fills from disk and keeps in step (POST explorer starts that, once).
  async function autoImport(){if(autoImport.started)return false;autoImport.started=true;try{await request('explorer',{method:'POST',quiet:true});await loadBoards();if(autoImport.retry){clearTimeout(autoImport.retry);autoImport.retry=null}autoImport.failures=0;return true}catch(_){autoImport.started=false;autoImport.failures=(autoImport.failures||0)+1;if(!autoImport.retry)autoImport.retry=setTimeout(async()=>{autoImport.retry=null;if(await autoImport())await refresh()},Math.min(30000,2000*2**Math.min(autoImport.failures-1,4)));return false}}
  const editorArea=$('#code-editor textarea');editorArea.addEventListener('input',syncGutter);editorArea.addEventListener('scroll',syncGutter);editorArea.addEventListener('keydown',e=>{if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='s'){e.preventDefault();saveCode()}else if(e.key==='Escape'){e.preventDefault();closeEditor()}else if(e.key==='Tab'){e.preventDefault();editorArea.setRangeText('    ',editorArea.selectionStart,editorArea.selectionEnd,'end');syncGutter()}e.stopPropagation()});
  // Used by code-view.js (file panel, quick open) and agent-chat.js (chat with an agent).
  window.PlovaneWhiteboard={request,refresh,runCommand,commandProblem,rebuildSteps,askText,layerOpen,loadProviders,showConnections,pinMark,get planning(){return state.planning},get live(){return !!state.live},get providers(){return providerList},plan:planPrompt,applyPlan:applyPromptPlan,render,position,toast,flyTo,quoteArg,openModal,blocks:()=>boardBlocks(),get items(){return nest.items},get plo(){return tabs.active},switchBoard:file=>switchPlo(file),FILE_EXPLORER,MAIN_BOARD,get focus(){return focusEntry().id||null},get board(){return state.data},get commands(){return state.commands},get view(){return{scale:state.scale,x:state.x,y:state.y}},setView(x,y,scale){state.x=x;state.y=y;state.scale=scale;applyTransform()}};
  if(!window.plovaneDesktop?.goHome)$('[data-action="home"]')?.setAttribute('hidden','');  // the home page exists only in the desktop app
})();
