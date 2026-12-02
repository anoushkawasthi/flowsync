// Every screen as a function from the page's state to HTML. app.js decides what to show.

const icon = (name) => `<svg class="i" aria-hidden="true"><use href="#${name}"/></svg>`;
const mark = (name) => `<img class="mark" src="marks/${name}.svg" alt="">`;
const clock = (s) => `0:${String(Math.floor(s)).padStart(2, '0')}`;
const byId = Object.fromEntries(DECISIONS.map((d) => [d.id, d]));
const spoken = (words, from, to) => words.split(' ').map((w, i, all) => `<span data-at="${(from + ((to - from) * i) / all.length).toFixed(2)}">${w}</span>`).join(' ');

// The words of a title, each with the spoken word it comes from.
const FROM = { requests: 'requests', 100: 'hundred', minute: 'minute.', login: 'login', sessions: 'Sessions', Redis: 'Redis' };
const heard = (title) => title.split(' ').map((w) => `<span data-from="${FROM[w] || ''}">${w}</span>`).join(' ');

// How a decision is tied to others, as [words, ids].
function ties(d) {
  return [
    ['Replaced by', d.replacedBy ? [d.replacedBy] : []],
    ['Conflicts with', d.clash ? [d.clash] : []],
    ['Replaces', d.replaces ? [d.replaces] : []],
    ['Depends on', d.needs || []],
    ['Needed by', DECISIONS.filter((o) => o.needs?.includes(d.id)).map((o) => o.id)],
  ].filter(([, ids]) => ids.length);
}

// ---- shared parts
const BG = '<i class="bg"></i>'; // a block's colour, on its own so it can travel
const bar = (on) => `<header class="bar"><a class="brand" href="#start">${mark('buildberry').replace('class="', 'class="vt-brand ')}BuildBerry</a><nav aria-label="Pages"><a href="#start"${on === 'start' ? ' aria-current="page"' : ''}>Meetings</a><a href="#decisions"${on === 'decisions' ? ' aria-current="page"' : ''}>Decisions</a></nav></header>`;
const elder = `<p class="elder">${mark('elderberry')}<span><b>Elderberry</b>, decision site</span></p>`;
const player = (length) => `<div class="player vt-clip" data-length="${length}"><button class="play" type="button" data-do="play" aria-label="Play the clip">${icon('play')}${icon('pause')}</button><div class="track"><i></i></div><span class="time"><span data-now>0:00</span> / ${clock(length)}</span></div>`;

// ---- start a meeting
const PLACES = [['table', 'users-three', 'At the table', 'This laptop listens and speaks'], ['meet', 'video-camera', 'Google Meet', 'Mulberry joins your call'], ['recording', 'waveform', 'A recording', 'Play a sound file into a board']];
const READY = { table: ['Microphone hears you', 'Speaker works'], meet: ['Meet link works', 'Mulberry can ask to join'], recording: ['File opens', 'Voices are clear'] };
const FIX = 'Allow the microphone in Chrome’s address bar, then this checks again';

function startView(s) {
  const blocked = s.state === 'no-microphone';
  const lines = [...READY[s.place], 'Connection is good', 'Server has room for a meeting'];
  return `<div class="site"><main class="stage start">${bar('start')}
<h1>Start a meeting</h1>
<div class="places">${PLACES.map(([id, i, name, what]) => `<button type="button" data-do="place" data-id="${id}" aria-pressed="${s.place === id}">${icon(i)}<span>${name}<small>${what}</small></span>${s.place === id ? '<i class="under"></i>' : ''}</button>`).join('')}</div>
<div class="form"><div>
<div class="field"><label for="about">It’s about</label><input id="about" value="Login and API"></div>
<div class="field"><label for="who">Who’s here</label><ul class="names">${s.names.map((n) => `<li>${n}<button type="button" data-do="drop" data-id="${n}" aria-label="Remove ${n}">${icon('x')}</button></li>`).join('')}<li><input id="who" placeholder="Add a name"></li></ul></div>
<div class="field"><label for="words">Listen for</label><input id="words" value="Redis, Postgres, JWT, GraphQL, Vite"></div>
</div><ul class="ready" aria-label="Ready to start">${lines.map((l, i) => (blocked && i === 0 ? `<li class="fix">${icon('warning')}${FIX}</li>` : `<li>${icon('check')}${l}</li>`)).join('')}</ul></div>
<section class="slot agree vt-mulberry${blocked ? ' quiet' : ''}">${BG}<p><small>Read this aloud first</small>${ALOUD}</p>${blocked ? '<button class="btn" type="button" disabled>Everyone agreed, start</button>' : '<a class="btn y" href="#board">Everyone agreed, start</a>'}</section>
</main>
<aside class="rail vt-side">${elder}<h2>Past meetings</h2>${PAST.map(([t, when, sum]) => `<a class="trip" href="#decisions"><b>${t}</b><span>${when}</span><span class="c">${sum}</span></a>`).join('')}</aside></div>`;
}

// ---- live board
// state: [items in the record, minutes, Mulberry's word, the line under it]
const BOARD = {
  empty: [0, 0, 'Listening'],
  talk: [4, 24, 'Listening'],
  asking: [5, 24, 'Listening'],
  thinking: [7, 31, 'Thinking'],
  redis: [8, 37, 'Listening'],
  hand: [8, 37, 'Hand up'],
  speaking: [8, 37, 'Speaking'],
  said: [8, 37, 'Listening'],
  muted: [7, 30, 'Muted', 'Still listening, won’t speak'],
  paused: [7, 30, 'Paused', 'Not listening, nothing is saved'],
  reconnecting: [5, 24, 'Reconnecting', 'Sound is kept for 60 seconds'],
  'catching-up': [5, 25, 'Catching up', 'Hearing the last 40 seconds'],
  over: [10, 45, 'Meeting over', '14:00 to 14:45'],
  full: [12, 44, 'Listening'],
};
// The story moves on by itself here: [next state, after how long]
const NEXT = { talk: ['asking', 1900], redis: ['hand', 2300], speaking: ['said', 4600] };
const ASKING = { final: ['final', 'Final', 'Final. Nobody owns it yet.'], idea: ['idea', 'Idea', 'Kept as an idea.'], none: ['off', 'Taken off', 'Taken off the board.'] };
const question = (off = '') => `<p class="q">Final, or just an idea?</p><div class="set"><button class="btn y" type="button" data-do="answer" data-id="final"${off}>Final</button><button class="btn g" type="button" data-do="answer" data-id="idea"${off}>Just an idea</button><button class="btn g" type="button" data-do="answer" data-id="none"${off}>Not a decision</button></div>`;
const answered = (a) => `<p class="q">${ASKING[a][2]}</p><div class="set"><button class="btn g" type="button" data-do="answer" data-id="">${icon('arrow-u-up-left')}Undo</button></div>`;
const talk = (lines) => `<dl class="talk" aria-label="What’s being said">${lines.map(([who, words]) => `<div><dt>${who}</dt><dd>${words.split(' ').map((w) => `<span data-src="${w.replace(/[,?]/g, '')}">${w}</span>`).join(' ')}</dd></div>`).join('')}</dl>`;
const skip = (to, time) => `<a class="skip" href="#board/${to}">Skip ahead to ${time}</a>`;
const point = (n, title) => `<section class="point"><span class="n">${n}</span><h1>${heard(title)}</h1></section>`;
const PAST_ONE = 'Keep login sessions in Postgres, <del>Redis</del>';

function boardStage(s) {
  const slot = (html, kind = '') => `<section class="slot ${kind}" aria-live="polite">${BG}${html}</section>`;
  switch (s.state) {
    case 'empty': return '<section class="point"><h1 class="first">Decisions will appear here as you talk.</h1></section>' + skip('talk', '14:24');
    case 'talk': return `${point(4, ITEMS[3].title)}${talk(TALK.limit)}`;
    case 'redis': return `${point(8, ITEMS[7].title)}${talk(TALK.redis)}`;
    case 'thinking': return `<section class="point"><h1 class="asked">What limit did we set on the API?</h1></section>${talk(TALK.ask)}`;
    case 'hand': return `${point(8, ITEMS[7].title)}${slot(`<p class="rule">Goes against number 1, settled at 14:12</p><h2>${PAST_ONE}</h2><div class="set"><a class="btn k" href="#board/speaking">Call on Mulberry</a><button class="btn w" type="button" data-do="hear">${icon('play')}Hear 14:12</button><button class="btn c" type="button" data-do="later">Not now</button></div>`)}${talk(TALK.redis)}`;
    case 'speaking': return `${point(8, ITEMS[7].title)}${slot(`<p class="rule">Mulberry says</p><p class="speech">${ANSWER.split(' ').map((w) => `<span>${w}</span>`).join(' ')}</p><div class="set"><a class="btn k" href="#board/hand">${icon('stop')}Stop</a><a class="btn w" href="#decision">Open the decision</a></div>`)}${talk(TALK.redis)}`;
    case 'said': return `${point(8, ITEMS[7].title)}${slot(`<p class="rule">Mulberry said</p><p class="speech">${ANSWER}</p><div class="set"><a class="btn" href="#decision">Open the decision</a></div>`, 'quiet')}${talk(TALK.redis)}`;
    case 'muted': case 'paused': return `${point(7, ITEMS[6].title)}${s.state === 'muted' ? talk(TALK.tests) : ''}`;
    case 'reconnecting': return `${point(5, ITEMS[4].title)}${slot(question(' disabled'), 'quiet')}${talk(TALK.limit)}`;
    case 'catching-up': return `${point(5, ITEMS[4].title)}${slot(question(' disabled'), 'quiet')}${talk([['Kabir', 'Theek hai, final.']])}`;
    case 'over': return `<section class="point"><dl class="sum"><div><dt>final</dt><dd>${s.answer === 'final' ? 5 : 4}</dd></div><div><dt>ideas</dt><dd>${s.answer === 'idea' ? 3 : 2}</dd></div><div><dt>open</dt><dd>1</dd></div></dl><p class="lost">2 minutes not heard, from 14:31</p></section>${slot(s.answer ? answered(s.answer) : `<p class="rule">Still waiting: number 10, ${ITEMS[9].title}</p>${question()}`, s.answer ? 'quiet' : '')}`;
    case 'full': return `${point(12, ITEMS[11].title)}${talk([['Ishaan', 'Status page pe rate limit bhi dikha sakte hain, baad mein.']])}`;
    default: return `${point(5, ITEMS[4].title)}${slot(s.answer ? answered(s.answer) : question(), s.answer ? 'quiet' : '')}${talk(TALK.limit)}${skip('redis', '14:37')}`;
  }
}

function disc(state) {
  if (state === 'hand' || state === 'speaking') return `<span class="disc vt-mulberry ${state}">${state === 'speaking' ? '<i class="ring"></i><i class="ring"></i>' : ''}<span class="face hand-disc">${icon('hand-palm')}</span></span>`;
  const flag = { muted: 'speaker-slash', paused: 'pause', reconnecting: 'warning' }[state];
  const off = ['paused', 'reconnecting', 'over'].includes(state);
  return `<span class="disc vt-mulberry ${state}${off ? ' off' : ''}">${off || state === 'muted' ? '' : '<i class="ring"></i>'}<span class="face">${mark('mulberry')}</span>${flag ? `<span class="flag">${icon(flag)}</span>` : ''}</span>`;
}

function boardActs(state) {
  const ask = `<button class="btn" type="button"${['reconnecting', 'catching-up'].includes(state) ? ' disabled' : ''}>${icon('microphone')}Ask</button>`;
  const mute = `<a class="btn" href="#board/muted">${icon('speaker-slash')}Mute</a>`;
  if (state === 'over') return '';
  if (state === 'paused') return `<a class="btn y" href="#board/muted">${icon('play')}Resume</a>`;
  if (state === 'muted') return `${ask}<a class="btn" href="#board">${icon('speaker-high')}Unmute</a>`;
  return state === 'speaking' ? mute : ask + mute;
}

function boardView(s) {
  const [count, min, word, under = 'Mulberry, meeting agent'] = BOARD[s.state];
  const waiting = { asking: 5, reconnecting: 5, 'catching-up': 5, over: 10 }[s.state];
  const up = s.state === 'hand' || s.state === 'speaking';
  const row = (item, i) => {
    const n = i + 1;
    if (n > count) return `<li class="free"><span class="n">${n}</span></li>`;
    const [cls, tag] = n === waiting ? (s.answer ? ASKING[s.answer] : ['wait', 'Final?']) : [item.kind, { final: 'Final', idea: 'Idea', open: 'Open', job: item.owner }[item.kind]];
    const title = item.html || item.title;
    return `<li class="${n === waiting && !s.answer ? '' : cls}${up && n === 1 ? ' lit' : ''}${n === waiting ? ' is-waiting' : ''}">${up && n === 1 ? BG : ''}<span class="n">${n}</span>${item.open ? `<a class="t vt-title" href="#decision">${title}</a>` : `<span class="t">${title}</span>`}<span class="tag ${cls}">${BG}<b>${tag}</b></span></li>`;
  };
  const tools = s.state === 'over'
    ? '<a class="tool" href="#start">All meetings</a>'
    : `${s.state === 'paused' ? '' : `<a class="tool" href="#board/paused" aria-label="Pause listening">${icon('pause')}<span>Pause</span></a>`}<a class="tool" href="#board/over" aria-label="End the meeting">${icon('sign-out')}<span>End</span></a>`;
  return `<div class="live${up || s.state === 'said' ? ' up' : ''}"><main class="stage">
<section class="mul" aria-label="Mulberry" aria-live="polite">${disc(s.state)}<div><p class="state">${word}</p><p class="who">${under}</p></div><div class="acts">${boardActs(s.state)}</div></section>
${boardStage(s)}</main>
<aside class="rec vt-side"><header>${mark('buildberry').replace('class="', 'class="vt-brand ')}<h2>Login and API</h2><span class="min">${min} min</span><div class="tools">${tools}</div></header>
<ol class="rows" aria-label="This meeting so far">${ITEMS.map(row).join('')}</ol></aside></div>`;
}

// ---- one decision
function decisionView(s) {
  const fact = (t, d) => `<div><dt>${t}</dt><dd>${d}</dd></div>`;
  const clip = s.state === 'no-clip'
    ? '<p>Voices from this meeting were deleted on 9 Dec. The words are kept.</p>'
    : player(24);
  return `<div class="site"><main class="stage one">${bar('decisions')}
<p class="crumb"><span class="tag final">${BG}<b>Final</b></span>Wed 2 Dec, 14:12, in Login and API</p>
<h1 class="vt-title">${PAST_ONE}</h1>
<p class="why">${byId.sessions.why}</p>
<section class="slot quiet" data-clip>${BG}<h2>Hear it being decided</h2>${clip}
<dl class="lines">${CLIP.map(([who, words, from, to], i) => `<div${i === 1 ? ' class="key"' : ''}><dt>${who}</dt><dd>${spoken(words, from, to)}</dd></div>`).join('')}</dl></section>
<p class="after">Meera tapped Final. <a class="link" href="#board">Open the meeting</a></p></main>
<aside class="rail vt-side">${elder}<dl class="facts">
${fact('Not chosen', '<del>Redis</del><small>Faster, but one more server to run and watch.</small>')}
${fact('Holds while', 'There are fewer than 10,000 users')}
${fact('Owner', '<button type="button" class="link">No owner yet, choose one</button>')}
${fact('Replaces', '<a class="link" href="#decisions/jwt">Use JWT tokens for login</a><small>12 Nov</small>')}
${fact('Depends on', '<a class="link" href="#decisions/postgres">Postgres is the only database</a><small>5 Nov</small>')}
${fact('Covers', `src/auth, db/sessions<span class="mk">${mark('cranberry')}<span>Cranberry<small>pull request check, warns on changes here</small></span></span><span class="mk">${mark('blueberry')}<span>Blueberry<small>VS Code extension, shows this beside the files</small></span></span>`)}
${fact('History', '<span class="h">14:12 Made final by Meera<br>14:37 Redis came up again. Mulberry raised its hand.</span>')}
</dl></aside></div>`;
}

// ---- decisions: a map with a column for each meeting, or a list
const W = 1100, H = 700, COLS = [96, 297, 498, 699, 900];
const MEETINGS = [['5 Nov', 'First planning'], ['12 Nov', 'Database and login'], ['19 Nov', 'Order screen'], ['26 Nov', 'Testing and backups'], ['2 Dec', 'Login and API']];
const BANDS = [['Data', 46], ['Login', 150], ['API', 346], ['Running it', 532], ['Team rules', 622]];
// id: [column, top, height], on a drawing 1100 wide and 700 high
const NODES = { postgres: [0, 58, 50], search: [2, 58, 50], backup: [3, 58, 50], jwt: [1, 172, 50], sessions: [4, 162, 70], email: [1, 262, 50], index: [4, 262, 50], rest: [4, 358, 50], refresh: [2, 446, 50], limit: [4, 436, 70], server: [0, 544, 50], compose: [1, 544, 50], tests: [3, 634, 50], approval: [4, 634, 50] };
const x = (v) => `${((v / W) * 100).toFixed(2)}%`, y = (v) => `${((v / H) * 100).toFixed(2)}%`;
const matches = (d, q) => !q || [d.title, d.choice, d.why, d.area].join(' ').toLowerCase().includes(q.trim().toLowerCase());

function mapPart(s) {
  const line = (cls, d) => `<path class="${cls}" pathLength="1" d="${d}"/>`;
  return `<div class="scroll"><div class="plan">
<svg viewBox="0 0 ${W} ${H}" aria-hidden="true">${BANDS.map(([, top]) => line('rule', `M0 ${top}H${W}`)).join('')}
${line('join', 'M120 108V130H993V162')}${line('join', 'M522 108V130')}${line('join', 'M723 108V130')}${line('join', 'M924 232V262')}${line('join', 'M924 408V436')}${line('join', 'M256 569H294')}
${line('swap', 'M470 197H888')}${line('swap', 'M878 188L890 197L878 206')}${line('clash', 'M684 471H900')}</svg>
${MEETINGS.map(([date, name], i) => `<p class="m" style="left: ${x(COLS[i] + 8)}; top: 0">${date}<small>${name}</small></p>`).join('')}
${BANDS.map(([name, top]) => `<p class="b" style="left: 0; top: ${y(top + 20)}; width: 8%">${name}</p>`).join('')}
<p class="pill" style="left: ${x(680)}; top: ${y(197)}">replaced by</p><p class="pill y" style="left: ${x(792)}; top: ${y(471)}">conflict</p>
${DECISIONS.map((d) => { const [c, top, h] = NODES[d.id]; return `<button type="button" class="node${d.replacedBy ? ' gone' : ''}${d.id === s.id ? ' picked' : ''}${matches(d, s.q) ? '' : ' dim'}" data-do="pick" data-id="${d.id}" aria-pressed="${d.id === s.id}" data-col="${c}" style="left: ${x(COLS[c])}; top: ${y(top)}; width: ${x(186)}; height: ${y(h)}">${d.id === s.id ? BG : ''}<span${d.id === 'sessions' && d.id === s.id ? ' class="vt-title"' : ''}>${d.title.replace('every night', 'nightly')}</span></button>`; }).join('')}
</div></div><p class="key">A thin line joins a decision to the one it depends on.</p>`;
}

function listPart(s) {
  const item = (d) => {
    const t = ties(d).find(([w]) => w !== 'Needed by' && w !== 'Depends on');
    return `<li><button type="button" class="${d.replacedBy ? 'gone' : ''}${d.id === s.id ? ' picked' : ''}" data-do="pick" data-id="${d.id}" aria-pressed="${d.id === s.id}"><span class="t">${d.title}</span><span class="when">${d.date}</span>${t ? `<span class="tie${t[0] === 'Conflicts with' ? ' bad' : ''}">${t[0]}: ${byId[t[1][0]].title}</span>` : ''}</button>${d.id === s.id ? `<div class="open"><p>${d.choice}</p><p>${d.why}</p>${player(d.clip)}${d.id === 'sessions' ? '<a class="link" href="#decision">Open the decision</a>' : ''}</div>` : ''}</li>`;
  };
  const found = DECISIONS.filter((d) => matches(d, s.q));
  const areas = [...new Set(found.map((d) => d.area))];
  return `<div class="list">${areas.map((a) => `<section><h2>${a}</h2><ul>${found.filter((d) => d.area === a).map(item).join('')}</ul></section>`).join('') || '<p>No decision has those words.</p>'}</div>`;
}

function decisionsView(s) {
  const d = byId[s.id];
  const show = (v, i, name) => `<button type="button" data-do="show" data-id="${v}" aria-pressed="${s.view === v}">${icon(i)}${name}</button>`;
  return `<div class="site${s.view === 'list' ? ' as-list' : ''}"><main class="stage wide">${bar('decisions')}
<div class="find"><h1>Decisions</h1><label>${icon('magnifying-glass')}<input id="search" type="search" value="${s.q.replace(/"/g, '&quot;')}" placeholder="Search decisions" aria-label="Search decisions"></label><div class="switch" role="group" aria-label="View">${show('map', 'tree-structure', 'Map')}${show('list', 'list-bullets', 'List')}</div></div>
${s.view === 'map' ? mapPart(s) : listPart(s)}</main>
<aside class="rail vt-side">${elder}<div class="panel" data-clip aria-live="polite"><span class="tag ${d.replacedBy ? 'gone' : 'final'}">${BG}<b>${d.replacedBy ? 'Replaced' : 'Final'}</b></span><h2>${d.title}</h2><p class="choice">${d.choice}</p><p>${d.why}</p>
${d.clash ? `<p class="clash">${CLASH}</p>` : ''}${player(d.clip)}<p class="from">${d.meeting}, ${d.date}</p>
<dl class="ties">${ties(d).map(([word, ids]) => `<div><dt>${word}</dt><dd>${ids.map((i) => `<button type="button" data-do="pick" data-id="${i}">${byId[i].title}</button>`).join('')}</dd></div>`).join('')}</dl>
${d.id === 'sessions' ? '<a class="link" href="#decision">Open the decision</a>' : ''}</div></aside></div>`;
}

const VIEWS = { start: startView, board: boardView, decision: decisionView, decisions: decisionsView };
