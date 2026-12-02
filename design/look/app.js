// Chooses the screen from the address (#board/hand), keeps the page's state and answers the buttons.
// ?theme=dark or ?theme=light sets the theme; without it the page follows the computer.

const app = document.getElementById('app');
const phone = matchMedia('(max-width: 760px)');
const state = { page: '', state: '', answer: '', place: 'table', names: ['Meera', 'Kabir', 'Ishaan', 'Tara'], id: 'sessions', view: phone.matches ? 'list' : 'map', q: '' };

function theme() {
  const asked = new URLSearchParams(location.search).get('theme');
  document.documentElement.dataset.theme = asked || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
}

let timer = 0;
// Draw the page for a new state, and play what changed.
function go(next) {
  const was = { ...state };
  clearTimeout(timer);
  Motion.stop();
  const places = Motion.before(app);
  const draw = () => {
    Object.assign(state, next);
    const { id, selectionStart: at } = document.activeElement || {};
    document.documentElement.classList.toggle('on-board', state.page === 'board');
    app.innerHTML = VIEWS[state.page](state);
    const field = id && document.getElementById(id);
    if (field) { field.focus(); if (at != null) field.setSelectionRange(at, at); }
  };
  if (was.page && was.page !== next.page && next.page) {
    Motion.turn(() => { draw(); scrollTo(0, 0); if (state.page === 'decisions') Motion.draw(app); });
  } else {
    draw();
    if (was.page) Motion.change(app, was, state, places);
  }
  const then = state.page === 'board' && NEXT[state.state];
  if (then) timer = setTimeout(() => { location.hash = `#board/${then[0]}`; }, then[1]);
}

function route() {
  const [name, part = ''] = location.hash.slice(1).split('/');
  const page = VIEWS[name] ? name : 'start';
  const next = { page, state: page === 'board' && !BOARD[part] ? 'asking' : part, answer: '' };
  if (page === 'decisions') {
    if (byId[part]) next.id = part;
    if (part === 'map' || part === 'list') next.view = part;
  }
  go(next);
}

const actions = {
  place: (id) => ({ place: id }),
  drop: (id) => ({ names: state.names.filter((n) => n !== id) }),
  answer: (id) => ({ answer: id }),
  pick: (id) => ({ id }),
  show: (id) => ({ view: id }),
};

document.addEventListener('click', (e) => {
  const t = e.target.closest('[data-do]');
  if (!t) return;
  const { do: what, id } = t.dataset;
  if (what === 'play') Motion.play(t.closest('.player'));
  else if (what === 'hear') t.lastChild.textContent = t.classList.toggle('on') ? 'Playing 14:12' : 'Hear 14:12';
  else if (what === 'later') location.hash = '#board';
  else go(actions[what](id));
});
document.addEventListener('input', (e) => { if (e.target.id === 'search') go({ q: e.target.value }); });
document.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && e.target.id === 'who' && e.target.value.trim()) {
    const name = document.createElement('i');
    name.textContent = e.target.value.trim();
    e.target.value = '';
    go({ names: [...state.names, name.innerHTML.replace(/"/g, '&quot;')] });
  }
});
addEventListener('hashchange', route);
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', theme);
theme();
route();
