import RFB from '/novnc/core/rfb.js';

const $ = (id) => document.getElementById(id);
const address = (path) => `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}${path}`;
const ARRIVE = { duration: 280, easing: 'cubic-bezier(.2, .8, .2, 1)' };
const still = matchMedia('(prefers-reduced-motion: reduce)');
let rfb;

const arrive = (...things) => things.forEach((thing, i) => still.matches || thing.animate(
  [{ opacity: 0, transform: 'translateY(12px)' }, { opacity: 1, transform: 'none' }],
  { ...ARRIVE, delay: i * 40, fill: 'backwards' }));

const curly = (text) => text.replaceAll("'", '’');

async function post(path, body = '') {
  const answer = await fetch(path, { method: 'POST', body });
  if (!answer.ok) throw new Error(curly(await answer.text()));
}

async function open() {
  const given = decodeURIComponent(location.hash.slice(1));
  if (given) { // the link carries the password after #, which browsers never send anywhere
    history.replaceState(null, '', '/');
    await post('/login', given).catch(() => {});
  }
  const signedIn = (await fetch('/signed-in')).ok;
  $('login').hidden = signedIn;
  $('room').hidden = !signedIn;
  if (signedIn) {
    arrive(...document.querySelectorAll('aside > *'));
    showScreen();
    follow();
  } else {
    arrive(...$('login').children);
    $('password').focus();
  }
}

$('login').onsubmit = async (event) => {
  event.preventDefault();
  const wrong = event.target.querySelector('.wrong'), button = event.target.querySelector('button');
  wrong.textContent = '';
  button.disabled = true;
  try { await post('/login', $('password').value); await open(); } catch (problem) { wrong.textContent = problem.message; }
  button.disabled = false;
};

function showScreen() {
  rfb = new RFB($('screen'), address('/screen'), { wsProtocols: ['binary'] });
  rfb.scaleViewport = true;
  rfb.background = 'transparent';
  rfb.addEventListener('connect', () => { $('lost').hidden = true; });
  rfb.addEventListener('disconnect', () => { $('lost').hidden = false; setTimeout(showScreen, 2000); });
}

function follow() {
  const events = new WebSocket(address('/events'));
  events.onmessage = (message) => draw(JSON.parse(message.data));
  events.onclose = () => {
    draw({ state: 'Reconnecting', what: 'The room can’t be reached.', levels: { call: 0, agent: 0 }, usage: '' });
    setTimeout(follow, 2000);
  };
}

function draw(now) {
  now.what = curly(now.what);
  if ($('state').textContent !== now.state || $('what').textContent !== now.what) {
    $('state').textContent = now.state;
    $('what').textContent = now.what;
    arrive($('state'), $('what'));
  }
  for (const who of ['call', 'agent']) $(who).style.setProperty('--level', now.levels[who]);
  $('usage').textContent = now.usage;
}

$('test').onclick = () => {
  $('problem').textContent = '';
  post('/test-sound').catch((problem) => { $('problem').textContent = problem.message; });
};
// It's typed key by key and ends with Enter, so it works from a phone too. Letters outside Latin have their number
// plus 0x1000000.
$('type').onsubmit = (event) => {
  event.preventDefault();
  for (const letter of $('text').value) {
    const code = letter.codePointAt(0);
    rfb?.sendKey(code < 0x100 ? code : 0x1000000 + code, null);
  }
  rfb?.sendKey(0xff0d, 'Enter');
  $('text').value = '';
};

open().catch(() => setTimeout(() => location.reload(), 2000));
