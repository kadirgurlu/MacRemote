'use strict';
const $ = id => document.getElementById(id);
const screen = $('screen'), screenArea = $('screenArea'), screenCard = $('screenCard');
const state = {
  paired: false, ready: false, run: 0, mode: 'direct',
  position: { x: .5, y: .5 }, pointers: new Map(), gesture: null,
  queue: [], sending: false, frameNumber: '', objectURL: '', frames: 0,
  inputTimer: 0, pollInterval: 100
};
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const clamp = (v, a=0, b=1) => Math.max(a, Math.min(b, v));
function status(label, live=false) {
  $('statusText').textContent = label;
  $('topStatus').classList.toggle('live', live);
  $('connectionBadge').textContent = '● ' + label;
}
function message(text) {
  $('remoteMessage').hidden = !text;
  $('remoteMessage').textContent = text;
}
async function api(path, options={}, timeout=10000) {
  const c = new AbortController();
  const timer = setTimeout(() => c.abort(), timeout);
  try {
    return await fetch(path, {
      credentials: 'same-origin', cache: 'no-store', ...options, signal: c.signal
    });
  } finally { clearTimeout(timer); }
}
function post(path, body, extra={}) {
  return api(path, {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body), ...extra
  });
}
function pairedView() {
  $('pairView').hidden = true; $('remoteView').hidden = false;
  $('pairError').hidden = true; $('pairCode').value = ''; $('pairCode').type = 'password';
  $('showCode').textContent = 'Göster'; $('demoNotice').hidden = true;
  state.paired = true; state.ready = false; state.frameNumber = ''; state.frames = 0; state.pollInterval = 100;
  status('Bağlanıyor'); message('');
  const run = ++state.run;
  pollStatus(run);
  pollFrames(run);
}
function unpairedView(text='') {
  ++state.run; state.paired = false; state.ready = false;
  state.queue = []; state.pointers.clear(); state.gesture = null;
  clearTimeout(state.inputTimer); state.inputTimer = 0;
  screen.hidden = true; screen.removeAttribute('src');
  if (state.objectURL) URL.revokeObjectURL(state.objectURL);
  state.objectURL = '';
  $('screenPlaceholder').hidden = false; $('pointerHint').hidden = true;
  $('keyboardOverlay').hidden = true; $('textInput').value = '';
  $('remoteView').hidden = true; $('pairView').hidden = false;
  $('pairError').hidden = !text; $('pairError').textContent = text;
  screenCard.classList.remove('expanded'); $('exitFullscreen').hidden = true;
  if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(()=>{});
  status('Bağlantı yok');
}
async function pollStatus(run) {
  while (state.paired && state.run === run) {
    try {
      const r = await api('/api/status');
      if (state.run !== run) return;
      if (r.status === 401) { unpairedView('Oturum sona erdi. MacBook terminalindeki yeni kodu girin.'); return; }
      if (!r.ok) throw Error('status');
      const info = await r.json();
      if (state.run !== run) return;
      $('demoNotice').hidden = !info.demo;
      state.pollInterval = 1000 / clamp(Number(info.fpsTarget) || 10, 1, 15);
      if (!info.ready) {
        status('İzinler bekleniyor');
        message('Ekran yakalama hazır değil. MacBook terminalini ve macOS izinlerini kontrol edin.');
      }
    } catch {
      if (state.run === run) { status('Bağlantı kesintisi'); }
    }
    await pause(2500);
  }
}
async function pollFrames(run) {
  let failures = 0, countAt = performance.now(), count = 0;
  while (state.paired && state.run === run) {
    const started = performance.now();
    try {
      const r = await api('/api/frame' + (state.frameNumber ? '?after=' + encodeURIComponent(state.frameNumber) : ''), {}, 6000);
      if (state.run !== run) return;
      if (r.status === 401) { unpairedView('Oturum süresi doldu veya bağlantı sonlandırıldı.'); return; }
      if (r.status !== 204) {
        if (!r.ok) throw Error('frame');
        const blob = await r.blob();
        if (state.run !== run) return;
        const url = URL.createObjectURL(blob);
        const decoder = new Image(); decoder.src = url;
        try { await decoder.decode(); }
        catch { URL.revokeObjectURL(url); throw Error('decode'); }
        if (state.run !== run) { URL.revokeObjectURL(url); return; }
        const old = state.objectURL;
        state.objectURL = url; screen.src = url;
        if (old) URL.revokeObjectURL(old);
        screen.hidden = false; $('screenPlaceholder').hidden = true;
        state.frameNumber = r.headers.get('X-Frame-Number') || '';
        $('frameMeta').textContent = decoder.naturalWidth + ' × ' + decoder.naturalHeight + ' · JPEG';
        count++;
      }
      state.ready = true; failures = 0;
      status('Bağlandı', true);
      if (countAt + 1000 <= performance.now()) {
        const fps = Math.round(count * 1000 / (performance.now()-countAt));
        $('frameStatus').textContent = fps ? fps + ' FPS · CANLI' : 'CANLI · EKRAN SABİT';
        count = 0; countAt = performance.now();
      }
    } catch {
      if (state.run !== run) return;
      failures++; state.ready = false;
      state.pointers.clear(); state.gesture = null;
      status('Yeniden bağlanıyor');
      $('frameStatus').textContent = 'Bağlantı bekleniyor';
      if (failures === 1) releaseInput();
      if (failures >= 2) {
        screen.hidden = true; $('screenPlaceholder').hidden = false;
        state.frameNumber = '';
        message('Canlı görüntü kesildi. Bağlantı otomatik olarak yeniden deneniyor.');
      }
    }
    if (!failures && $('remoteMessage').textContent.startsWith('Canlı görüntü kesildi')) message('');
    if (!failures && $('remoteMessage').textContent.startsWith('Ekran yakalama hazır değil')) message('');
    await pause(failures ? Math.min(2000, failures * 250) : Math.max(20, state.pollInterval - (performance.now()-started)));
  }
}
$('pairForm').addEventListener('submit', async e => {
  e.preventDefault(); $('pairButton').disabled = true; $('pairError').hidden = true;
  try {
    const r = await post('/api/pair', {code: $('pairCode').value.trim()});
    if (r.ok) pairedView();
    else {
      const descriptions = {401:'Kod geçersiz. MacBook terminalinde görüntülenen kodu kontrol edin.',409:'Başka bir kontrol oturumu açık. MacBook sunucusunda bağlantıyı sonlandırın.',429:'Çok fazla deneme. Bir dakika sonra yeniden deneyin.'};
      $('pairError').textContent = descriptions[r.status] || 'Eşleştirme yapılamadı.';
      $('pairError').hidden = false;
    }
  } catch {
    $('pairError').textContent = 'Sunucuya ulaşılamadı. Wi-Fi/VPN ve güvenilir HTTPS bağlantısını kontrol edin.';
    $('pairError').hidden = false;
  } finally { $('pairButton').disabled = false; }
});
$('showCode').addEventListener('click', () => {
  const p = $('pairCode'); p.type = p.type === 'password' ? 'text' : 'password';
  $('showCode').textContent = p.type === 'password' ? 'Göster' : 'Gizle';
  $('showCode').setAttribute('aria-label', p.type === 'password' ? 'Kodu göster':'Kodu gizle');
});
$('logoutBtn').addEventListener('click', async () => {
  $('logoutBtn').disabled = true; state.ready = false; state.queue = []; ++state.run;
  try {
    const r = await post('/api/logout', {});
    if (!r.ok && r.status !== 401) throw Error('logout');
    unpairedView();
  } catch {
    unpairedView('Bağlantı yerelde kapatıldı fakat sunucu onayı alınamadı. MacBook üzerinde Ctrl+C ile erişimi iptal edin.');
  } finally { $('logoutBtn').disabled = false; }
});
// A single ordered sender prevents down/up and key combinations from racing.
function enqueue(...events) {
  if (!state.paired || !state.ready) return false;
  for (const item of events) {
    const last = state.queue[state.queue.length-1];
    if (item.type === 'move' && last?.type === 'move') state.queue[state.queue.length-1] = item;
    else state.queue.push(item);
  }
  if (state.queue.length > 256) {
    state.queue = [{type:'release'}];
    message('Giriş kuyruğu doldu; güvenlik için bekleyen hareketler bırakıldı.');
    if (!state.sending) void drainInput();
    return false;
  }
  if (!state.sending && !state.inputTimer) state.inputTimer = setTimeout(() => {state.inputTimer=0; drainInput();}, 16);
  return true;
}
async function drainInput() {
  if (state.sending || !state.paired) return;
  state.sending = true;
  const run = state.run;
  try {
    while (state.queue.length && state.paired && state.run === run) {
      const events = state.queue.splice(0, 64);
      const r = await post('/api/input', {events});
      if (state.run !== run) return;
      if (r.status === 401) { unpairedView('Oturum sona erdi.'); return; }
      if (!r.ok) throw Error('input');
    }
  } catch {
    if (state.run === run) {
      state.queue = []; state.pointers.clear(); state.gesture = null;
      message('Giriş iletilemedi. Tuşlar ve fare düğmeleri serbest bırakılıyor.');
      try { await post('/api/input', {events:[{type:'release'}]}, {keepalive:true}); } catch {}
    }
  } finally {
    state.sending = false;
    if (state.queue.length && state.paired) void drainInput();
  }
}
function releaseInput() {
  state.pointers.clear(); state.gesture = null;
  if (!state.paired) return;
  state.queue = [{type:'release'}];
  void drainInput();
}
function emergencyRelease() {
  if (!state.paired) return;
  state.pointers.clear(); state.gesture = null;
  state.queue = [{type:'release'}];
  void drainInput();
  // keepalive is best-effort on browser suspension; native watchdog is independent.
  void post('/api/input',{events:[{type:'release'}]},{keepalive:true}).catch(()=>{});
}
window.addEventListener('blur', emergencyRelease);
document.addEventListener('visibilitychange', () => { if(document.hidden) emergencyRelease(); });
window.addEventListener('pagehide', emergencyRelease);

function pos(e) {
  const b = screen.getBoundingClientRect();
  return {x:clamp((e.clientX-b.left)/b.width), y:clamp((e.clientY-b.top)/b.height)};
}
function setPosition(p) {
  state.position = p;
  if (state.mode === 'trackpad' && !screen.hidden) {
    const s = screen.getBoundingClientRect(), a = screenArea.getBoundingClientRect();
    const dot = $('pointerHint'); dot.hidden = false;
    dot.style.left = (s.left-a.left + p.x*s.width) + 'px';
    dot.style.top = (s.top-a.top + p.y*s.height) + 'px';
  }
}
function move(p) {setPosition(p); enqueue({type:'move',...p});}
function click(button='left', point=state.position) {
  setPosition(point);
  enqueue({type:'button',button,down:true,...point},{type:'button',button,down:false,...point});
}
function changeMode(mode) {
  releaseInput(); state.mode=mode;
  $('directMode').setAttribute('aria-pressed',String(mode==='direct'));
  $('trackpadMode').setAttribute('aria-pressed',String(mode==='trackpad'));
  $('modeHint').textContent = mode==='direct' ? 'Konuma dokunarak tıklayın; sürüklemek için parmağınızı hareket ettirin. İki parmakla kaydırın.' : 'Parmağınızla imleci hareket ettirin; dokunarak tıklayın. İki parmakla kaydırın.';
  $('pointerHint').hidden = mode==='direct';
  if (mode==='trackpad') setPosition(state.position);
}
$('directMode').addEventListener('click',()=>changeMode('direct'));
$('trackpadMode').addEventListener('click',()=>changeMode('trackpad'));
$('leftClick').addEventListener('click',()=>click('left'));
$('rightClick').addEventListener('click',()=>click('right'));
$('releaseBtn').addEventListener('click',releaseInput);
screen.addEventListener('contextmenu', e=>e.preventDefault());
screen.addEventListener('pointerdown', e=>{
  if (!state.ready) return;
  e.preventDefault(); screen.focus({preventScroll:true});
  try {screen.setPointerCapture(e.pointerId);} catch {}
  state.pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
  if (state.pointers.size >= 2) {
    if (state.gesture?.drag) enqueue({type:'button',button:'left',down:false,...state.position});
    state.gesture={kind:'scroll',sumX:0,sumY:0};
    return;
  }
  const start=pos(e);
  state.gesture={kind:e.pointerType==='mouse'?'mouse':'touch',start,
    sx:e.clientX,sy:e.clientY,drag:false,moved:false,button:e.button===2?'right':'left'};
  if (e.pointerType==='mouse') {
    if (e.button !== 0 && e.button !== 2) {state.gesture=null;return;}
    setPosition(start);
    enqueue({type:'button',button:state.gesture.button,down:true,...start});
  }
});
screen.addEventListener('pointermove', e=>{
  if (!state.ready) return;
  const prev=state.pointers.get(e.pointerId);
  if (!prev) {if(e.pointerType==='mouse'&&state.mode==='direct'&&e.buttons===0) move(pos(e));return;}
  e.preventDefault();
  const dx=e.clientX-prev.x, dy=e.clientY-prev.y, g=state.gesture;
  state.pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
  if (!g) return;
  if(g.kind==='scroll') {
    if(state.pointers.size<2)return;
    g.sumX+=dx/2;g.sumY+=dy/2;
    const sx=Math.trunc(g.sumX/11),sy=Math.trunc(g.sumY/11);
    if(sx||sy){g.sumX-=sx*11;g.sumY-=sy*11;enqueue({type:'scroll',dx:clamp(sx,-100,100),dy:clamp(sy,-100,100)});}
    return;
  }
  const threshold=Math.hypot(e.clientX-g.sx,e.clientY-g.sy)>5;
  if(threshold)g.moved=true;
  if(g.kind==='mouse') {move(pos(e));return;}
  if(state.mode==='trackpad') {
    const b=screen.getBoundingClientRect();
    move({x:clamp(state.position.x+dx*1.55/b.width),y:clamp(state.position.y+dy*1.55/b.height)});
  } else if (g.moved) {
    if(!g.drag){enqueue({type:'button',button:'left',down:true,...g.start});g.drag=true;}
    move(pos(e));
  }
});
function finish(e,cancel=false) {
  const g=state.gesture;
  if (!state.pointers.has(e.pointerId)) return;
  state.pointers.delete(e.pointerId);
  if (!g) return;
  if (g.kind==='scroll') {if(!state.pointers.size)state.gesture=null;return;}
  if (cancel) releaseInput();
  else if(g.kind==='mouse') {
    const p=pos(e);setPosition(p);enqueue({type:'button',button:g.button,down:false,...p});
  } else if(g.drag) {
    const p=pos(e);setPosition(p);enqueue({type:'button',button:'left',down:false,...p});
  } else if(!g.moved) click('left',state.mode==='direct'?pos(e):state.position);
  state.gesture=null;
}
screen.addEventListener('pointerup',e=>finish(e));
screen.addEventListener('pointercancel',e=>finish(e,true));
screen.addEventListener('lostpointercapture',e=>finish(e,true));
screen.addEventListener('wheel',e=>{
  if(!state.ready)return;e.preventDefault();
  const multiplier=e.deltaMode===1?1:e.deltaMode===2?8:.035;
  const line=v=>v===0?0:clamp(Math.sign(v)*Math.max(1,Math.round(Math.abs(v)*multiplier)),-100,100);
  enqueue({type:'scroll',dx:line(-e.deltaX),dy:line(-e.deltaY)});
},{passive:false});
const keyPattern = /^(Key[A-Z]|Digit[0-9]|F([1-9]|1[0-2])|Enter|Escape|Tab|Space|Backspace|Delete|Home|End|PageUp|PageDown|Arrow(Left|Right|Up|Down)|(Shift|Control|Alt|Meta)(Left|Right)|Minus|Equal|Bracket(Left|Right)|Backslash|Semicolon|Quote|Backquote|Comma|Period|Slash)$/;
for (const type of ['keydown','keyup']) screen.addEventListener(type,e=>{
  if(!state.ready || !keyPattern.test(e.code) || e.isComposing)return;
  e.preventDefault();
  enqueue({type:'key',code:e.code,down:type==='keydown'});
});
screen.addEventListener('blur',releaseInput);
const keymap = {
  copy:['MetaLeft','KeyC'],paste:['MetaLeft','KeyV'],switch:['MetaLeft','Tab'],
  escape:['Escape'],tab:['Tab'],enter:['Enter'],delete:['Backspace'],
  up:['ArrowUp'],down:['ArrowDown'],left:['ArrowLeft'],right:['ArrowRight']
};
document.querySelectorAll('[data-shortcut]').forEach(button=>button.addEventListener('click',()=>{
  const keys=keymap[button.dataset.shortcut];
  if(keys) enqueue(...keys.map(code=>({type:'key',code,down:true})),...keys.slice().reverse().map(code=>({type:'key',code,down:false})));
}));
$('keyboardBtn').addEventListener('click',()=>{
  releaseInput(); $('keyboardOverlay').hidden=false; $('keyboardError').hidden=true; $('textInput').focus();
});
$('closeKeyboard').addEventListener('click',()=>{$('keyboardOverlay').hidden=true;$('textInput').value='';});
$('sendText').addEventListener('click',()=>{
  const value=$('textInput').value;
  if (!value) return;
  const parts = value.replace(/\r\n?/g,'\n').split('\n');
  if(parts.some(p=>/[\x00-\x1f\x7f-\x9f]/.test(p))) {
    $('keyboardError').textContent='Metin desteklenmeyen kontrol karakterleri içeriyor.'; $('keyboardError').hidden=false;return;
  }
  const events=[];
  for(let i=0;i<parts.length;i++){
    if(i)events.push({type:'key',code:'Enter',down:true},{type:'key',code:'Enter',down:false});
    if(parts[i])events.push({type:'text',text:parts[i]});
  }
  if (events.length > 64) { $('keyboardError').textContent='Çok fazla satır var. Metni daha küçük parçalar halinde gönderin.'; $('keyboardError').hidden=false; return; }
  if(enqueue(...events)) { $('textInput').value=''; $('keyboardError').hidden=true; }
  else { $('keyboardError').textContent='Bağlantı hazır değil. Metin gönderilemedi.'; $('keyboardError').hidden=false; }
});
async function exitFull() {
  if(document.fullscreenElement && document.exitFullscreen) {
    try{await document.exitFullscreen();}catch{}
  }
  screenCard.classList.remove('expanded');
  $('exitFullscreen').hidden=true;
}
$('fullscreenBtn').addEventListener('click',async()=>{
  $('exitFullscreen').hidden=false;
  if(screenCard.requestFullscreen) {
    try{await screenCard.requestFullscreen();return;}catch{}
  }
  screenCard.classList.add('expanded');
});
$('exitFullscreen').addEventListener('click',exitFull);
document.addEventListener('fullscreenchange',()=>{$('exitFullscreen').hidden=!(document.fullscreenElement||screenCard.classList.contains('expanded'));});
window.addEventListener('resize',()=>{if(state.mode==='trackpad')setPosition(state.position);});
if('serviceWorker' in navigator && window.isSecureContext) navigator.serviceWorker.register('/sw.js').catch(()=>{});
(async()=>{
  try{const r=await api('/api/status',{},3500);if(r.ok && !state.paired)pairedView();}catch{}
})();
