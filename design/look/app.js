// Chooses the screen from the address (#board/hand), keeps the page's state and answers the buttons.
// ?theme=dark or ?theme=light sets the theme; without it the page follows the computer.

const app = document.getElementById('app');
const phone = matchMedia('(max-width: 760px)');
const state = { page: 'start', state: '', answer: '', place: 'table', names: ['Meera', 'Kabir', 'Ishaan', 'Tara'], id: 'sessions', view: phone.matches ? 'list' : 'map', q: '' };

function theme() {
  const asked = new URLSearchParams(location.search).get('theme');
  document.documentElement.dataset.theme = asked || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
}

function render() {
  stopClip();
  const { id, selectionStart: at } = document.activeElement || {};
  document.documentElement.classList.toggle('on-board', state.page === 'board');
  app.innerHTML = VIEWS[state.page](state);
  const field = id && document.getElementById(id);
  if (field) { field.focus(); if (at != null) field.setSelectionRange(at, at); }
}

function route() {
  const [page, part = ''] = location.hash.slice(1).split('/');
  state.page = VIEWS[page] ? page : 'start';
  state.state = part;
  state.answer = '';
  if (state.page === 'board' && !BOARD[part]) state.state = 'asking';
  if (state.page === 'decisions') {
    if (byId[part]) state.id = part;
    if (part === 'map' || part === 'list') state.view = part;
  }
  render();
  scrollTo(0, 0);
}

// ---- voice clips: the picture of a clip playing, in step with its words
let clip = null;
function stopClip() {
  if (!clip) return;
  clearInterval(clip.timer);
  const button = clip.box.querySelector('.play');
  button.innerHTML = icon('play');
  button.setAttribute('aria-label', 'Play the clip');
  clip = null;
}
function playClip(box) {
  const same = clip?.box === box;
  stopClip();
  if (same) return;
  const length = Number(box.dataset.length);
  const words = [...(box.closest('[data-clip]')?.querySelectorAll('[data-at]') || [])];
  let at = Number(box.dataset.from || 0);
  if (at >= length) at = 0;
  const draw = () => {
    box.dataset.from = at;
    box.querySelector('.track i').style.transform = `scaleX(${at / length})`;
    box.querySelector('[data-now]').textContent = clock(at);
    words.forEach((w) => w.classList.toggle('later', at < length && Number(w.dataset.at) > at));
  };
  const button = box.querySelector('.play');
  button.innerHTML = icon('pause');
  button.setAttribute('aria-label', 'Pause the clip');
  clip = { box, timer: setInterval(() => { at = Math.min(length, at + 0.1); draw(); if (at >= length) stopClip(); }, 100) };
  draw();
}

const actions = {
  place: (id) => { state.place = id; },
  drop: (id) => { state.names = state.names.filter((n) => n !== id); },
  answer: (id) => { state.answer = id; },
  later: () => { location.hash = '#board'; },
  pick: (id) => { state.id = id; },
  show: (id) => { state.view = id; },
};

document.addEventListener('click', (e) => {
  const t = e.target.closest('[data-do]');
  if (!t) return;
  const { do: what, id } = t.dataset;
  if (what === 'play') { playClip(t.closest('.player')); return; }
  if (what === 'hear') { t.lastChild.textContent = t.classList.toggle('on') ? 'Playing 14:12' : 'Hear 14:12'; return; }
  actions[what](id);
  render();
});
document.addEventListener('input', (e) => { if (e.target.id === 'search') { state.q = e.target.value; render(); } });
document.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && e.target.id === 'who' && e.target.value.trim()) {
    const name = document.createElement('i');
    name.textContent = e.target.value.trim();
    state.names.push(name.innerHTML.replace(/"/g, '&quot;'));
    e.target.value = '';
    render();
  }
});
addEventListener('hashchange', route);
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', theme);
theme();
route();
