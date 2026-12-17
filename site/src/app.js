// freedive.run: the live demo, the drop's states, the use cases, the copy
// button and the scroll reveals. No tracking, no third parties, nothing leaves
// the page. Every word comes from the page itself (data-* attributes), so this
// file is the same in every language.
(() => {
 'use strict';
 document.documentElement.classList.add('js');
 const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
 const $ = (s, r = document) => r.querySelector(s);
 const $$ = (s, r = document) => [...r.querySelectorAll(s)];
 const sleep = ms => new Promise(r => setTimeout(r, ms));
 const SVG = 'http://www.w3.org/2000/svg';
 const icon = name => {
  const s = document.createElementNS(SVG, 'svg'), u = document.createElementNS(SVG, 'use');
  s.setAttribute('aria-hidden', 'true'); u.setAttribute('href', '#i-' + name); s.append(u); return s;
 };
 const seen = (el, fn, threshold = 0.25) => {
  if (!el) return;
  new IntersectionObserver(([e]) => fn(e.isIntersecting), {threshold}).observe(el);
 };

 // ---- the nav gets its line once the page has moved
 const nav = $('#nav'), top = document.createElement('div');
 top.style.cssText = 'position:absolute;top:0;left:0;width:1px;height:8px;pointer-events:none';
 document.body.prepend(top);
 seen(top, on => nav.classList.toggle('scrolled', !on), 0);

 // ---- reveal as things scroll in
 const io = new IntersectionObserver(es => es.forEach(e => {
  if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
 }), {rootMargin: '0px 0px -8% 0px'});
 $$('.rv, #track').forEach(el => io.observe(el));

 // ---- the hero: a request, from the bar to the answer
 const demo = $('#demo');
 if (demo) {
  const D = demo.dataset, scene = $('.scene', demo);
  let W = 640;  // the scene's own width: 640, or 440 on phones
  const fit = () => {
   W = demo.clientWidth < 560 ? 440 : 640;
   demo.classList.toggle('narrow', W === 440);
   scene.style.setProperty('--k', demo.clientWidth / W);
  };
  new ResizeObserver(fit).observe(demo); fit();
  const bar = $('.bar', scene), typed = $('.typed', bar), ph = $('.ph', bar);
  const card = $('.card', scene), heard = $('.heard', card), status = $('.status', card), stext = $('.stext', card), reply = $('.reply', card);
  const search = $('.search', scene), q = $('.q', scene), result = $('.result', scene);
  const pilot = $('.pilot', scene), tag = $('.ptag', pilot);
  let run = 0, visible = false, x = 470, y = 400;
  const halt = id => { if (id !== run) throw 0; };
  const wait = async (ms, id) => { await sleep(ms); halt(id); };
  const place = (nx, ny) => { x = nx; y = ny; pilot.style.setProperty('--x', nx + 'px'); pilot.style.setProperty('--y', ny + 'px'); };
  const box = el => {
   const s = scene.getBoundingClientRect(), r = el.getBoundingClientRect(), k = s.width / W;
   return {x: (r.left - s.left) / k, y: (r.top - s.top) / k, w: r.width / k, h: r.height / k};
  };
  const say = t => {
   tag.textContent = t || '';
   if (t) tag.append(document.createElement('i'));
   stext.textContent = t || '';
  };
  const state = s => { pilot.dataset.s = s; pilot.classList.toggle('idle', s === 'idle'); };
  const type = async (el, text, ms, id) => {
   for (let i = 1; i <= text.length; i++) { el.textContent = text.slice(0, i); await wait(ms, id); }
  };
  const spawn = (cls, px, py) => {
   const b = document.createElement('span'); b.className = cls;
   b.style.left = px + 'px'; b.style.top = py + 'px'; scene.append(b);
   setTimeout(() => b.remove(), 1200);
  };
  const fly = async (tx, ty, id) => {
   const fx = x, fy = y, mx = (fx + tx) / 2, my = Math.min(fy, ty) - 70, ms = 950;
   const at = t => [(1 - t) ** 2 * fx + 2 * (1 - t) * t * mx + t * t * tx, (1 - t) ** 2 * fy + 2 * (1 - t) * t * my + t * t * ty];
   const frames = [0, .25, .5, .75, 1].map(t => { const [px, py] = at(t); return {transform: `translate(${px}px,${py}px)`}; });
   pilot.animate(frames, {duration: ms, easing: 'cubic-bezier(.45,0,.2,1)'});
   for (const t of [.2, .35, .5, .65, .8]) setTimeout(() => { if (id === run) { const [px, py] = at(t); spawn('bub', px - 3, py + 8); } }, ms * t);
   place(tx, ty);
   await wait(ms, id);
  };
  const reset = () => {
   typed.textContent = ''; ph.hidden = false; heard.textContent = ''; reply.textContent = ''; status.hidden = false;
   card.classList.remove('on'); bar.classList.remove('working'); search.classList.remove('focus'); q.textContent = '';
   result.classList.remove('on'); state('idle'); say(''); if (W === 440) place(330, 380); else place(470, 400);
  };
  const play = async id => {
   reset();
   await wait(900, id);
   ph.hidden = true;
   await type(typed, D.req, 45, id);
   await wait(450, id);
   typed.textContent = ''; ph.hidden = false;
   heard.textContent = `“${D.req}”`; card.classList.add('on'); bar.classList.add('working');
   state('thinking'); say(D.think);
   await wait(1600, id);
   state('working'); say(D.click);
   const s = box(search);
   await fly(s.x + 24, s.y + s.h / 2 - 2, id);
   spawn('ring', s.x + 26, s.y + s.h / 2); search.classList.add('focus');
   await wait(380, id);
   say(D.type);
   await type(q, D.query, 75, id);
   await wait(350, id);
   result.classList.add('on'); say(D.read);
   const r = box($('strong', result));
   await fly(Math.min(r.x + r.w + 8, W - 170), r.y + 4, id);
   await wait(1100, id);
   state('done'); say(D.done); status.hidden = true; reply.textContent = D.reply; bar.classList.remove('working');
   await wait(3600, id);
  };
  const loop = async () => {
   const id = ++run;
   try { while (id === run) await play(id); } catch { /* stopped: off screen or hidden */ }
  };
  const still = () => {  // reduced motion: the finished request, no movement
   reset(); heard.textContent = `“${D.req}”`; card.classList.add('on'); status.hidden = true; reply.textContent = D.reply;
   q.textContent = D.query; search.classList.add('focus'); result.classList.add('on');
   const r = box($('strong', result)); state('done'); say(D.done); place(Math.min(r.x + r.w + 8, W - 170), r.y + 4);
  };
  if (reduce) requestAnimationFrame(still);
  else {
   seen(demo, on => { visible = on; if (on) loop(); else run++; });
   document.addEventListener('visibilitychange', () => { if (document.hidden) run++; else if (visible) loop(); });
  }
 }

 // ---- the drop's states: pick one, or watch them go by
 const pond = $('#pond'), ptag = $('#pondtag'), sbtns = $$('#states button');
 if (pond && sbtns.length) {
  let current = 0, auto = !reduce, onScreen = false;
  const pick = (i, byUser) => {
   current = i;
   sbtns.forEach((b, j) => { b.setAttribute('aria-selected', String(i === j)); b.tabIndex = i === j ? 0 : -1; });
   pond.dataset.s = 'none'; void pond.offsetWidth;  // restart the state's animation
   pond.dataset.s = sbtns[i].dataset.s; ptag.textContent = sbtns[i].dataset.label;
   if (byUser) auto = false;
  };
  sbtns.forEach((b, i) => b.addEventListener('click', () => pick(i, true)));
  $('#states').addEventListener('keydown', e => {
   const d = {ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1}[e.key];
   if (!d) return;
   e.preventDefault();
   const n = (current + d + sbtns.length) % sbtns.length; pick(n, true); sbtns[n].focus();
  });
  pick(0);
  seen(pond, on => { onScreen = on; });
  setInterval(() => { if (auto && onScreen && !document.hidden) pick((current + 1) % sbtns.length); }, 3400);
 }

 // ---- use cases: the request, its steps, the answer
 const cbtns = $$('#clist button'), cs = $('#cstage');
 if (cs && cbtns.length) {
  const ctyped = $('.typed', cs), cmode = $('.cmode', cs), slog = $('.slog', cs), creply = $('.reply', cs);
  let crun = 0, cur = 0;
  const show = async i => {
   const id = ++crun, d = cbtns[i].dataset; cur = i;
   cbtns.forEach((b, j) => { b.setAttribute('aria-selected', String(i === j)); b.tabIndex = i === j ? 0 : -1; });
   cmode.textContent = d.mode; slog.textContent = ''; creply.classList.remove('on'); creply.textContent = d.reply;
   const steps = d.steps.split('|'), waitAt = d.wait === undefined ? -1 : +d.wait, point = !!d.point;
   const items = steps.map((t, k) => {
    const li = document.createElement('li');
    const kind = k === waitAt ? 'wait' : point && k < steps.length - 1 ? 'point' : 'ok';
    li.className = kind === 'ok' ? '' : kind;
    li.append(icon({ok: 'check', wait: 'hourglass-medium', point: 'hand-pointing'}[kind]), document.createTextNode(t));
    slog.append(li); return li;
   });
   if (reduce) { ctyped.textContent = d.req; items.forEach(li => li.classList.add('on')); creply.classList.add('on'); return; }
   ctyped.textContent = '';
   for (let n = 1; n <= d.req.length; n++) { if (id !== crun) return; ctyped.textContent = d.req.slice(0, n); await sleep(24); }
   for (const li of items) { await sleep(430); if (id !== crun) return; li.classList.add('on'); }
   await sleep(450); if (id === crun) creply.classList.add('on');
  };
  cbtns.forEach((b, i) => b.addEventListener('click', () => show(i)));
  $('#clist').addEventListener('keydown', e => {
   const d = {ArrowDown: 1, ArrowUp: -1}[e.key];
   if (!d) return;
   e.preventDefault();
   const n = (cur + d + cbtns.length) % cbtns.length; show(n); cbtns[n].focus();
  });
  let started = false;
  seen(cs, on => { if (on && !started) { started = true; show(0); } });
 }

 // ---- Esc, Esc: pressed when the section comes into view
 const keys = $$('#keys .key');
 if (keys.length && !reduce) {
  let pressing = false;
  const press = async () => {
   if (pressing) return; pressing = true;
   for (const k of keys) { k.classList.add('down'); await sleep(140); k.classList.remove('down'); await sleep(160); }
   pressing = false;
  };
  seen($('#keys'), on => { if (on) press(); }, 0.6);
 }

 // ---- the language menu closes on a click elsewhere or on Esc
 const menus = $$('details.lang');
 document.addEventListener('click', e => menus.forEach(m => { if (m.open && !m.contains(e.target)) m.open = false; }));
 document.addEventListener('keydown', e => {
  if (e.key === 'Escape') menus.forEach(m => { if (m.open) { m.open = false; $('summary', m).focus(); } });
 });

 // ---- copy the install commands
 document.querySelectorAll('.term button[data-target]').forEach(cb => {
  const label = $('span', cb);
  cb.addEventListener('click', async () => {
   const text = document.getElementById(cb.dataset.target).innerText.replace(/^[›$] /gm, '');
   try { await navigator.clipboard.writeText(text); label.textContent = cb.dataset.copied; }
   catch { label.textContent = cb.dataset.fail; }
   setTimeout(() => { label.textContent = cb.dataset.copy; }, 2200);
  });
 });
})();
