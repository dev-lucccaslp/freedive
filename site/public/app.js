// The modes switcher and the copy button. No tracking, no third parties.
{
 const lang = (document.documentElement.lang || 'en').slice(0, 2);
 const MODES = {
  pt: [
   {t:'Simulação', b:'Simulando', p:'Planeja cada clique e cada tecla e mostra tudo, sem tocar em nada.',
    l:[['O modo padrão, para conferir antes de soltar',''],['Nenhum clique e nenhuma tecla chegam aos seus apps','r']],
    s:[['Clicaria em “Arquivo”','plano'],['Digitaria a lista','plano'],['Salvaria com Ctrl+S','plano']]},
   {t:'No app', b:'Trabalhando', p:'Age só dentro do app que você escolheu. O ponteiro do mouse fica onde está.',
    l:[['Usa o UI Automation do Windows, sem mexer no seu mouse',''],['Só as janelas do app escolhido são vistas','r']],
    s:[['Focou o texto','feito'],['Foi até o fim','feito'],['Digitando a lista','agora',1]]},
   {t:'Tela toda', b:'Trabalhando', p:'Usa o seu teclado e o seu mouse de verdade, na tela inteira e em qualquer monitor, para abrir apps e ir de um ao outro.',
    l:[['A gota mergulha até o ponto antes do clique; o seu ponteiro volta',''],['Mexer no mouse assume o controle; Esc duas vezes para tudo','r'],['Antes de enviar ou apagar, 4 s para você cancelar; pagamento e senha pedem Sim','']],
    s:[['Trouxe o Chrome que já estava aberto','feito'],['Digitou “cotação do euro”','feito'],['Lendo o resultado','agora',1]]},
   {t:'Guia', b:'Explicando', p:'Explica e aponta o caminho na tela, mas nunca clica nem digita.',
    l:[['A gota mergulha até o lugar certo e mostra o caminho',''],['Desenha círculos, setas e caixas; recusa qualquer ação','r']],
    s:[['O modo escuro fica em Exibir','aponta'],['Depois em Tema','aponta'],['Nada foi clicado','']]}
  ],
  en: [
   {t:'Dry run', b:'Simulating', p:'Plans every click and key and shows it all, touching nothing.',
    l:[['The default mode, to check before you let it act',''],['No click and no key reaches your apps','r']],
    s:[['Would click “File”','plan'],['Would type the list','plan'],['Would save with Ctrl+S','plan']]},
   {t:'In app', b:'Working', p:'Acts only inside the app you chose. Your mouse pointer stays where it is.',
    l:[['Uses Windows UI Automation, without moving your mouse',''],['Only the chosen app’s windows are seen','r']],
    s:[['Focused the text','done'],['Went to the end','done'],['Typing the list','now',1]]},
   {t:'Whole screen', b:'Working', p:'Uses your real keyboard and mouse, on the whole screen and any monitor, to open apps and move between them.',
    l:[['The drop dives to the spot before the click; your pointer comes back',''],['Moving the mouse takes over; Esc twice stops everything','r'],['Before sending or deleting, 4 s for you to cancel; payments and passwords ask for Yes','']],
    s:[['Brought forward the Chrome already open','done'],['Typed “euro exchange rate”','done'],['Reading the result','now',1]]},
   {t:'Guide', b:'Explaining', p:'Explains and points the way on screen, but never clicks or types.',
    l:[['The drop dives to the right place and shows the way',''],['Draws circles, arrows and boxes; refuses any action','r']],
    s:[['Dark mode is under View','points'],['Then under Theme','points'],['Nothing was clicked','']]}
  ],
  es: [
   {t:'Simulación', b:'Simulando', p:'Planifica cada clic y cada tecla y lo muestra todo, sin tocar nada.',
    l:[['El modo por defecto, para revisar antes de soltarlo',''],['Ningún clic ni tecla llega a tus apps','r']],
    s:[['Haría clic en “Archivo”','plan'],['Escribiría la lista','plan'],['Guardaría con Ctrl+S','plan']]},
   {t:'En la app', b:'Trabajando', p:'Actúa solo dentro de la app que elegiste. El puntero del ratón se queda donde está.',
    l:[['Usa UI Automation de Windows, sin mover tu ratón',''],['Solo se ven las ventanas de la app elegida','r']],
    s:[['Enfocó el texto','hecho'],['Fue hasta el final','hecho'],['Escribiendo la lista','ahora',1]]},
   {t:'Pantalla completa', b:'Trabajando', p:'Usa tu teclado y tu ratón de verdad, en toda la pantalla y en cualquier monitor, para abrir apps y pasar de una a otra.',
    l:[['La gota bucea hasta el punto antes del clic; tu puntero vuelve',''],['Mover el ratón toma el control; Esc dos veces lo detiene todo','r'],['Antes de enviar o borrar, 4 s para que canceles; pagos y contraseñas piden Sí','']],
    s:[['Trajo al frente el Chrome ya abierto','hecho'],['Escribió “cotización del euro”','hecho'],['Leyendo el resultado','ahora',1]]},
   {t:'Guía', b:'Explicando', p:'Explica y señala el camino en la pantalla, pero nunca hace clic ni escribe.',
    l:[['La gota bucea hasta el lugar correcto y muestra el camino',''],['Dibuja círculos, flechas y cuadros; rechaza cualquier acción','r']],
    s:[['El modo oscuro está en Ver','señala'],['Después en Tema','señala'],['No se hizo clic en nada','']]}
  ]
 };
 const COPY = {pt: ['Copiar comandos', 'Copiado', 'Selecione e copie acima'],
               en: ['Copy commands', 'Copied', 'Select and copy above'],
               es: ['Copiar comandos', 'Copiado', 'Selecciona y copia arriba']}[lang] || ['Copy commands', 'Copied', 'Select and copy above'];
 const modes = MODES[lang] || MODES.en;
 const tabs = [...document.querySelectorAll('.switch button')];
 const $ = id => document.getElementById(id);
 const show = i => {
  const m = modes[i];
  tabs.forEach((b, j) => b.setAttribute('aria-selected', String(i === j)));
  $('m-t').textContent = m.t; $('m-p').textContent = m.p; $('m-b').textContent = m.b;
  $('m-l').innerHTML = m.l.map(([x, c]) => `<li class="${c}">${x}</li>`).join('');
  $('m-s').innerHTML = m.s.map(([x, e, now]) => `<div class="${now ? 'now' : ''}">${x}<em>${e}</em></div>`).join('');
  [...$('m-seg').children].forEach((s, j) => s.classList.toggle('on', i === j));
 };
 tabs.forEach((b, i) => b.addEventListener('click', () => show(i)));
 document.querySelector('.switch').addEventListener('keydown', e => {
  const i = tabs.findIndex(b => b.getAttribute('aria-selected') === 'true');
  if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
   const n = (i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length; show(n); tabs[n].focus();
  }
 });
 show(0);
 const b = $('copy');
 b.addEventListener('click', async () => {
  const text = $('cmd').innerText.replace(/^› /gm, '');
  try { await navigator.clipboard.writeText(text); b.textContent = COPY[1]; }
  catch { b.textContent = COPY[2]; }
  setTimeout(() => { b.textContent = COPY[0]; }, 2200);
 });
}

// Scroll effects: no tracking, nothing leaves the page.
{
 const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
 const nav = document.querySelector('nav');
 const screen = document.querySelector('.screen');
 const groups = ['.models .names', '.head', '.bento', '.comp picture', '.comp .notes', '.switch', '.mode', '.priv > div', '.rows', '.term', '.req'];
 const items = [];
 for (const sel of groups) {
  for (const el of document.querySelectorAll(sel)) {
   // A group's children come in one after the other.
   const kids = ['.bento', '.comp .notes', '.rows', '.req', '.models .names'].includes(sel) ? [...el.children] : [el];
   kids.forEach((k, i) => { k.classList.add('reveal'); k.style.setProperty('--d', (i * 0.07).toFixed(2) + 's'); items.push(k); });
  }
 }
 if (still || !('IntersectionObserver' in window)) {
  items.forEach(el => el.classList.add('in'));
 } else {
  const io = new IntersectionObserver(entries => {
   for (const e of entries) if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
  }, {rootMargin: '0px 0px -8% 0px', threshold: 0.12});
  items.forEach(el => io.observe(el));
 }
 let ticking = false;
 const onScroll = () => {
  ticking = false;
  const y = scrollY;
  nav.classList.toggle('scrolled', y > 8);
  if (still || !screen) return;
  // The demo screen starts tilted back and straightens up as you scroll to it.
  const r = screen.getBoundingClientRect();
  const p = Math.min(1, Math.max(0, 1 - (r.top - innerHeight * 0.18) / (innerHeight * 0.7)));
  const e = 1 - Math.pow(1 - p, 3);
  screen.style.transform = `rotateX(${(1 - e) * 14}deg) scale(${0.92 + 0.08 * e})`;
  document.querySelector('.hero').style.setProperty('--par', (y * 0.25).toFixed(1) + 'px');
 };
 addEventListener('scroll', () => { if (!ticking) { ticking = true; requestAnimationFrame(onScroll); } }, {passive: true});
 onScroll();
}
