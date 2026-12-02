// Behaviour shared by the pages of all three directions: the made-up decisions,
// the decision map, the clip player and the board's questions. Looks live in each
// direction's style.css.

const DECISIONS = [
  { id: 'postgres', area: 'Data', title: 'Postgres is the only database', choice: 'Orders, menus and logins all live in one Postgres database.', why: 'Everyone on the team already knows it, and one database is enough for one canteen.', meeting: 'First planning', date: '5 Nov', clip: 18 },
  { id: 'search', area: 'Data', title: 'Search the menu with Postgres', choice: 'Menu search uses the search built into Postgres.', why: 'The menu has about 200 dishes, so a search server has nothing to speed up.', meeting: 'Order screen', date: '19 Nov', clip: 21, needs: ['postgres'] },
  { id: 'backup', area: 'Data', title: 'Back up the database every night', choice: 'A full copy at 2 am, kept for 14 days.', why: 'No orders come in at night, and two weeks covers a holiday.', meeting: 'Testing and backups', date: '26 Nov', clip: 16, needs: ['postgres'] },
  { id: 'jwt', area: 'Login', title: 'Use JWT tokens for login', choice: 'The server hands out a token and stores nothing.', why: 'It was the quickest way to get login working.', meeting: 'Database and login', date: '12 Nov', clip: 14, replacedBy: 'sessions' },
  { id: 'sessions', area: 'Login', title: 'Keep login sessions in Postgres, not Redis', choice: 'Each login is a row in Postgres, deleted on logout.', why: 'It’s one less server to run. With tokens, logout didn’t work until the token ran out.', meeting: 'Login and API', date: '2 Dec', clip: 24, needs: ['postgres'], replaces: 'jwt' },
  { id: 'index', area: 'Login', title: 'Index user_id, with no query cache', choice: 'One index on user_id. No cache for now.', why: 'Login felt slow, and an index fixes it without another moving part.', meeting: 'Login and API', date: '2 Dec', clip: 19, needs: ['sessions'] },
  { id: 'email', area: 'Login', title: 'Log in with a college email', choice: 'Only college addresses can sign up.', why: 'It keeps orders to people on campus without checking IDs.', meeting: 'Database and login', date: '12 Nov', clip: 17 },
  { id: 'rest', area: 'API', title: 'Use REST, not GraphQL', choice: 'Plain REST endpoints.', why: 'GraphQL is more than this app needs.', meeting: 'Login and API', date: '2 Dec', clip: 12 },
  { id: 'limit', area: 'API', title: 'Limit the API to 100 requests a minute', choice: 'Counted per person, in middleware.', why: 'Without a limit, anyone can flood the API.', meeting: 'Login and API', date: '2 Dec', clip: 15, needs: ['rest'], clash: 'refresh' },
  { id: 'refresh', area: 'API', title: 'Refresh the order list twice a second', choice: 'The kitchen screen asks for new orders every half second.', why: 'The kitchen wants orders to show up at once.', meeting: 'Order screen', date: '19 Nov', clip: 20, clash: 'limit' },
  { id: 'server', area: 'Running it', title: 'Run everything on one server', choice: 'One small server for the site, the API and the database.', why: 'It fits the free tier, and one person can look after it.', meeting: 'First planning', date: '5 Nov', clip: 22 },
  { id: 'compose', area: 'Running it', title: 'Start it all with Docker Compose', choice: 'One file starts every part.', why: 'A new teammate can run the whole app with one command.', meeting: 'Database and login', date: '12 Nov', clip: 13, needs: ['server'] },
  { id: 'tests', area: 'Team rules', title: 'Tests pass before a merge', choice: 'A red test stops the merge.', why: 'The order screen broke twice in one week.', meeting: 'Testing and backups', date: '26 Nov', clip: 18 },
  { id: 'approval', area: 'Team rules', title: 'One approval on every pull request', choice: 'One teammate approves. Nobody pushes straight to main.', why: 'A second pair of eyes on every change.', meeting: 'Login and API', date: '2 Dec', clip: 16 },
];
const CLASH = 'Twice a second is 120 requests a minute, over the limit of 100.';

const byId = Object.fromEntries(DECISIONS.map((d) => [d.id, d]));
const $ = (q, el = document) => el.querySelector(q);
const $$ = (q, el = document) => [...el.querySelectorAll(q)];
const clock = (s) => `0:${String(Math.floor(s)).padStart(2, '0')}`;

// How a decision is tied to others, as [words, ids].
function ties(d) {
  const needed = DECISIONS.filter((o) => o.needs?.includes(d.id)).map((o) => o.id);
  return [
    ['Replaced by', d.replacedBy ? [d.replacedBy] : []],
    ['Conflicts with', d.clash ? [d.clash] : []],
    ['Replaces', d.replaces ? [d.replaces] : []],
    ['Depends on', d.needs || []],
    ['Needed by', needed],
  ].filter(([, ids]) => ids.length);
}

// ---- voice clips: the picture of a clip playing, in step with its words
let playing = null;
function stopClip() {
  if (!playing) return;
  clearInterval(playing.timer);
  playing.box.classList.remove('is-playing');
  $('[data-play]', playing.box)?.setAttribute('aria-pressed', 'false');
  playing = null;
}
function playClip(box) {
  const same = playing?.box === box;
  stopClip();
  if (same) return;
  const length = Number(box.dataset.length);
  let at = Number(box.dataset.at || 0);
  if (at >= length) at = 0;
  const words = $$('[data-w]', box);
  const bars = $$('[data-bar]', box);
  const draw = () => {
    box.dataset.at = at;
    box.style.setProperty('--at', at / length);
    $$('[data-now]', box).forEach((n) => { n.textContent = clock(at); });
    words.forEach((w) => w.classList.toggle('said', Number(w.dataset.w) <= at));
    bars.forEach((b, i) => b.classList.toggle('said', i / bars.length < at / length));
  };
  box.classList.add('is-playing');
  $('[data-play]', box)?.setAttribute('aria-pressed', 'true');
  playing = { box, timer: setInterval(() => { at = Math.min(length, at + 0.1); draw(); if (at >= length) stopClip(); }, 100) };
}

// Split the spoken lines into words, each with its second in the clip.
function timeWords() {
  $$('[data-clip] [data-from]').forEach((line) => {
    const from = Number(line.dataset.from), to = Number(line.dataset.to);
    const words = line.textContent.trim().split(/\s+/);
    line.replaceChildren(...words.flatMap((w, i) => {
      const s = document.createElement('span');
      s.dataset.w = (from + ((to - from) * i) / words.length).toFixed(2);
      s.textContent = w;
      return [s, ' '];
    }));
  });
}

// ---- decisions: map, list and the chosen one
function pick(id) {
  const d = byId[id];
  if (!d) return;
  stopClip();
  const near = new Set([id, ...ties(d).flatMap(([, ids]) => ids)]);
  $$('[data-d]').forEach((n) => {
    n.classList.toggle('is-picked', n.dataset.d === id);
    n.classList.toggle('is-near', near.has(n.dataset.d) && n.dataset.d !== id);
    if (n.hasAttribute('aria-pressed')) n.setAttribute('aria-pressed', n.dataset.d === id);
  });
  $$('[data-line]').forEach((l) => l.classList.toggle('is-near', l.dataset.line.split(' ').includes(id)));
  const p = $('[data-panel]');
  if (!p) return;
  p.dataset.state = d.replacedBy ? 'replaced' : d.clash ? 'clash' : 'final';
  $('[data-f=title]', p).textContent = d.title;
  $('[data-f=state]', p).textContent = d.replacedBy ? 'Replaced' : 'Final';
  $('[data-f=choice]', p).textContent = d.choice;
  $('[data-f=why]', p).textContent = d.why;
  $('[data-f=from]', p).textContent = `${d.meeting}, ${d.date}`;
  $('[data-f=clash]', p).textContent = d.clash ? CLASH : '';
  $('[data-f=ties]', p).innerHTML = ties(d).map(([w, ids]) => `<div data-tie="${w}"><dt>${w}</dt><dd>${ids.map((i) => `<button type="button" data-go="${i}">${byId[i].title}</button>`).join('')}</dd></div>`).join('');
  const clip = $('[data-clip]', p);
  clip.dataset.length = d.clip;
  clip.dataset.at = 0;
  clip.style.setProperty('--at', 0);
  $('[data-now]', clip).textContent = clock(0);
  $('[data-len]', clip).textContent = clock(d.clip);
}

function list(box) {
  const areas = [...new Set(DECISIONS.map((d) => d.area))];
  box.innerHTML = areas.map((a) => `<section><h2>${a}</h2><ul>${DECISIONS.filter((d) => d.area === a).map((d) => {
    const t = ties(d).filter(([w]) => w !== 'Needed by' && w !== 'Depends on')[0];
    return `<li><a href="decision.html" data-d="${d.id}" class="${d.replacedBy ? 'is-replaced' : ''}"><span class="t">${d.title}</span>${t ? `<span class="tie ${t[0].split(' ')[0].toLowerCase()}">${t[0]}: ${byId[t[1][0]].title}</span>` : ''}<span class="when">${d.date}</span></a></li>`;
  }).join('')}</ul></section>`).join('') + '<p class="none" hidden>No decision has those words.</p>';
}

function search(words) {
  const q = words.trim().toLowerCase();
  const hit = (id) => { const d = byId[id]; return !q || `${d.title} ${d.choice} ${d.why} ${d.area}`.toLowerCase().includes(q); };
  $$('[data-list] li').forEach((li) => { li.hidden = !hit($('[data-d]', li).dataset.d); });
  $$('[data-list] section').forEach((s) => { s.hidden = !$$('li:not([hidden])', s).length; });
  const none = $('[data-list] .none');
  if (none) none.hidden = DECISIONS.some((d) => hit(d.id));
  $$('[data-map] [data-d]').forEach((n) => n.classList.toggle('is-off', !hit(n.dataset.d)));
}

document.addEventListener('DOMContentLoaded', () => {
  timeWords();
  $$('[data-list]').forEach(list);
  const start = $('[data-panel]')?.dataset.panel;
  if (start) pick(start);

  const show = (v) => {
    document.body.dataset.view = v;
    $$('[data-show]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.show === v));
  };
  if ($('[data-map]')) show(matchMedia('(max-width: 760px)').matches ? 'list' : 'map');

  document.addEventListener('click', (e) => {
    const t = e.target.closest('[data-play],[data-go],[data-d],[data-show],[data-answer],[data-hand],[data-choose],[data-drop]');
    if (!t) return;
    const on = t.dataset;
    if ('play' in on) playClip(t.closest('[data-clip]'));
    else if (on.go) pick(on.go);
    else if (on.d) { if (t.tagName !== 'A' && !t.closest('a')) pick(on.d); }
    else if (on.show) show(on.show);
    else if (on.answer) document.body.dataset.answer = on.answer;
    else if (on.hand) { stopClip(); document.body.dataset.hand = on.hand; }
    else if (on.choose) {
      $$('[data-choose]').forEach((c) => c.setAttribute('aria-pressed', c === t));
      document.body.dataset.place = on.choose;
    } else if ('drop' in on) t.closest('li').remove();
  });
  document.addEventListener('keydown', (e) => {
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('g[data-d]')) { e.preventDefault(); pick(e.target.dataset.d); }
  });
  $('[data-search]')?.addEventListener('input', (e) => search(e.target.value));
});
