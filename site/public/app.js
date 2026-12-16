// The modes switcher and the copy button. No tracking, no third parties.
{
 const modes = [
  {t:'Simulação', b:'Simulando', p:'Planeja cada clique e cada tecla e mostra tudo, sem tocar em nada.',
   l:[['O modo padrão, para conferir antes de soltar',''],['Nenhum clique e nenhuma tecla chegam aos seus apps','r']],
   s:[['Clicaria em “Arquivo”','plano'],['Digitaria a lista','plano'],['Salvaria com Ctrl+S','plano']]},
  {t:'No app', b:'Trabalhando', p:'Age só dentro do app que você escolheu. O ponteiro do mouse fica onde está.',
   l:[['Usa o UI Automation do Windows, sem mexer no seu mouse',''],['Só as janelas do app escolhido são vistas','r']],
   s:[['Focou o texto','feito'],['Foi até o fim','feito'],['Digitando a lista','agora']]},
  {t:'Tela toda', b:'Trabalhando', p:'Usa o seu teclado e o seu mouse de verdade, na tela inteira e em qualquer monitor, para abrir apps e ir de um ao outro.',
   l:[['A gota mergulha até o ponto antes do clique; o seu ponteiro volta',''],['Mexer no mouse assume o controle; Esc duas vezes para tudo','r'],['Antes de enviar ou apagar, 4 s para você cancelar; pagamento e senha pedem Sim','']],
   s:[['Trouxe o Chrome que já estava aberto','feito'],['Digitou “cotação do euro”','feito'],['Lendo o resultado','agora']]},
  {t:'Guia', b:'Explicando', p:'Explica e aponta o caminho na tela, mas nunca clica nem digita.',
   l:[['A gota mergulha até o lugar certo e mostra o caminho',''],['Desenha círculos, setas e caixas; recusa qualquer ação','r']],
   s:[['O modo escuro fica em Exibir','aponta'],['Depois em Tema','aponta'],['Nada foi clicado','']]}
 ];
 const tabs = [...document.querySelectorAll('.switch button')];
 const $ = id => document.getElementById(id);
 const show = i => {
  const m = modes[i];
  tabs.forEach((b, j) => b.setAttribute('aria-selected', String(i === j)));
  $('m-t').textContent = m.t; $('m-p').textContent = m.p; $('m-b').textContent = m.b;
  $('m-l').innerHTML = m.l.map(([x, c]) => `<li class="${c}">${x}</li>`).join('');
  $('m-s').innerHTML = m.s.map(([x, e], k) => `<div class="${e === 'agora' ? 'now' : ''}">${x}<em>${e}</em></div>`).join('');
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
  try { await navigator.clipboard.writeText(text); b.textContent = 'Copiado'; }
  catch { b.textContent = 'Selecione e copie acima'; }
  setTimeout(() => { b.textContent = 'Copiar comandos'; }, 2200);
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
