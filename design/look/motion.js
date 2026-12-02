// How things move. Every function works on the elements already on the page, so it doesn't
// matter what drew them. Only transform, opacity, short line strokes and one text colour are animated.
// The rules behind the numbers are in ux.md, under "Motion".

const Motion = (() => {
  const CARRY = 'cubic-bezier(.32, .72, 0, 1)';  // one thing going to a new place
  const ARRIVE = 'cubic-bezier(.2, .8, .2, 1)';  // something new appearing
  const LEAVE = 'cubic-bezier(.4, 0, 1, 1)';     // something going away
  const MS = { leave: 140, arrive: 280, carry: 520, draw: 420 };
  const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  const $ = (root, q) => root.querySelector(q);
  const $$ = (root, q) => [...root.querySelectorAll(q)];
  let running = [];

  function run(el, frames, ms, ease = ARRIVE, delay = 0) {
    if (!el) return;
    if (calm()) { frames = [{ opacity: 0 }, { opacity: 1 }]; ms = 150; delay = 0; ease = 'linear'; }
    const a = el.animate(frames, { duration: ms, easing: ease, delay, fill: 'backwards' });
    running.push(a);
    a.finished.catch(() => {}).then(() => { running = running.filter((r) => r !== a); });
  }
  // A new move never waits for an old one: the old one jumps to its end.
  const settle = () => { running.forEach((a) => a.finish()); running = []; };

  // New things come up a few pixels, one shortly after the other.
  const rise = (els, delay = 0, gap = 30, by = 12) => els.filter(Boolean).forEach((el, i) => run(el, [{ opacity: 0, transform: `translateY(${by}px)` }, { opacity: 1, transform: 'none' }], MS.arrive, ARRIVE, delay + Math.min(i, 8) * gap));

  // Text goes from an old place to its own, keeping its shape. Blocks of colour also change shape.
  function carry(el, from, delay = 0, ms = MS.carry) {
    if (!el || !from) return;
    const to = el.getBoundingClientRect();
    if (!to.width || !from.box.width) return;
    const size = from.font / parseFloat(getComputedStyle(el).fontSize);
    const [sx, sy] = from.block ? [from.box.width / to.width, from.box.height / to.height] : [size, size];
    const start = `translate(${from.box.left - to.left}px, ${from.box.top - to.top}px) scale(${sx}, ${sy})`;
    run(el, [{ transformOrigin: '0 0', transform: start }, { transformOrigin: '0 0', transform: 'none' }], ms, CARRY, delay);
  }

  // A title travels word by word, so it can break into different lines on the way.
  const wordsOf = (el) => (el ? $$(el, '[data-w]').map((w) => ({ ...look(w), text: w.textContent })) : []);
  function carryWords(el, from, delay = 0, ms = MS.carry) {
    if (!el || !from.length) return;
    const left = [...from];
    $$(el, '[data-w]').forEach((w) => {
      const i = left.findIndex((f) => f.text === w.textContent);
      if (i < 0) run(w, [{ opacity: 0 }, { opacity: 1 }], 200, 'linear', delay + ms / 2);
      else carry(w, left.splice(i, 1)[0], delay, ms);
    });
  }

  const look = (el, block = false) => el && { el, block, box: el.getBoundingClientRect(), font: parseFloat(getComputedStyle(el).fontSize) };

  // Remember where things are, just before the page changes.
  function before(root) {
    settle();
    return {
      title: look($(root, '.point h1')), number: look($(root, '.point .n')), word: look($(root, '.agent .state')), face: look($(root, '.agent .face')),
      slot: look($(root, '.slot > .bg'), true), choice: look($(root, '.slot h2, .slot .speech')),
      waiting: look($(root, '.is-waiting .tag > .bg'), true), side: look($(root, '.side > .bg'), true),
      titleWords: wordsOf($(root, '.point h1')), theTitle: wordsOf($(root, '.the-title')), picked: look($(root, '.node.picked > .bg'), true), under: look($(root, '.places .under'), true),
      rows: $$(root, '.rows li:not(.free)').length,
    };
  }

  // The old thing fades out where it was, on top of the page, while the new one takes over.
  function ghost(old, to) {
    if (!old || calm()) return;
    const g = old.el.cloneNode(true);
    Object.assign(g.style, { position: 'fixed', left: `${old.box.left}px`, top: `${old.box.top}px`, width: `${old.box.width}px`, height: `${old.box.height}px`, margin: 0, font: old.css.font, letterSpacing: old.css.letterSpacing, color: old.css.color, background: old.css.background, borderRadius: old.css.borderRadius, textWrap: 'balance', pointerEvents: 'none', zIndex: 3 });
    g.setAttribute('aria-hidden', 'true');
    g.removeAttribute('id');
    document.body.append(g);
    const going = to
      ? [{ transformOrigin: '0 0', transform: 'none', opacity: 1 }, { opacity: 1, offset: .7 }, { transformOrigin: '0 0', transform: `translate(${to.left - old.box.left}px, ${to.top - old.box.top}px) scale(${to.width / old.box.width}, ${to.height / old.box.height})`, opacity: 0 }]
      : [{ opacity: 1 }, { opacity: 0 }];
    g.animate(going, { duration: to ? 420 : MS.leave, easing: to ? CARRY : LEAVE, fill: 'forwards' }).finished.catch(() => {}).then(() => g.remove());
  }
  // Styles have to be read while the old element is still on the page.
  function remember(was) {
    for (const k of ['title', 'number', 'word', 'face', 'slot', 'choice']) {
      if (!was[k]) continue;
      const c = getComputedStyle(was[k].el);
      was[k].css = { font: c.font, letterSpacing: c.letterSpacing, color: c.color, background: c.background, borderRadius: c.borderRadius };
    }
    return was;
  }

  // ---- the moments
  const land = (root, count) => rise($$(root, '.rows li:not(.free)').slice(count).flatMap((li) => [$(li, '.t'), $(li, '.tag')]), 0, 35);

  // Talk appears at the speed it's said.
  const talk = (root) => $$(root, '.talk [data-src]').forEach((w, i) => run(w, [{ opacity: 0, transform: 'translateY(4px)' }, { opacity: 1, transform: 'none' }], 180, ARRIVE, i * 85));

  // Words leave the talk and become the decision. Words nobody said come up between them.
  function heard(root, was) {
    ghost(was.title); ghost(was.number);
    $$(root, '.point h1 [data-from]').forEach((w, i) => {
      const said = w.dataset.from && $(root, `.talk [data-src="${w.dataset.from}"]`);
      if (said) carry(w, look(said), i * 25, 560);
      else run(w, [{ opacity: 0, transform: 'translateY(16px)' }, { opacity: 1, transform: 'none' }], MS.arrive, ARRIVE, 120 + i * 25);
    });
    rise([$(root, '.point .n')], 160);
    land(root, was.rows);
  }
  function ask(root, delay) {
    run($(root, '.slot > .bg'), [{ opacity: 0, transform: 'translateY(28px)' }, { opacity: 1, transform: 'none' }], 360, ARRIVE, delay);
    rise($$(root, '.slot > :not(.bg), .slot .set > *'), delay + 60, 25);
  }

  // The block of colour becomes the tag, and the words land in the place they keep.
  function settled(root, was) {
    const row = $(root, '.is-waiting');
    if (!row) return;
    carry($(row, '.tag > .bg'), was.slot);
    ghost(was.slot);
    carryWords($(row, '.t'), was.titleWords);
    run($(row, '.tag b'), [{ opacity: 0 }, { opacity: 1 }], 160, 'linear', 260);
    run($(root, '.slot > .bg'), [{ opacity: 0 }, { opacity: 1 }], 200, 'linear', 120);
    rise($$(root, '.slot > :not(.bg)'), 160);
  }
  function unsettled(root, was) {
    carry($(root, '.slot > .bg'), was.waiting, 0, 420);
    rise($$(root, '.slot > :not(.bg)'), 120);
  }

  // The hand goes up, reaches for the old decision in the record, and brings it to the front.
  function hand(root, was) {
    ghost(was.face); ghost(was.word);
    run($(root, '.agent .face'), [{ opacity: 0, transform: 'translateY(14px) scale(.86)' }, { opacity: 1, transform: 'none' }], 320);
    rise([$(root, '.agent .state')], 40);
    carryWords($(root, '.point h1'), was.titleWords, 0, 420);
    carry($(root, '.point .n'), was.number, 0, 420);
    const row = $(root, '.rows .lit');
    run($(row, '.bg'), [{ transformOrigin: '100% 0', transform: 'scaleX(0)' }, { transformOrigin: '100% 0', transform: 'none' }], 220);
    carry($(root, '.slot > .bg'), look(row, true), 140, 560);
    carryWords($(root, '.slot h2'), wordsOf($(row, '.t')), 140, 560);
    rise([$(root, '.slot .rule'), ...$$(root, '.slot .set > *')], 320, 30);
  }

  // Its words light up as it says them. They can all be read from the start.
  function speak(root, was) {
    ghost(was.choice); ghost(was.word); ghost(was.face);
    run($(root, '.agent .face'), [{ opacity: 0 }, { opacity: 1 }], 200, 'linear');
    rise([$(root, '.agent .state'), $(root, '.slot .rule'), ...$$(root, '.slot .set > *')], 0, 25);
    run($(root, '.slot .speech'), [{ opacity: 0 }, { opacity: 1 }], 160, 'linear', 80);
    const words = $$(root, '.slot .speech span');
    if (!calm()) words.forEach((w, i) => run(w, [{ opacity: .45 }, { opacity: 1 }], 200, 'linear', 200 + i * 260));
  }

  // Decisions come in meeting by meeting, then the lines that join them.
  function draw(root) {
    const plan = $(root, '.plan');
    if (!plan) return rise($$(root, '.list section'), 0, 40);
    rise($$(plan, '.m'), 0, 45, 6);
    $$(plan, '.node').forEach((n) => run($(n, '.the-title') ? $(n, '.bg') : n, [{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }], MS.arrive, ARRIVE, 60 + n.dataset.col * 45));
    const line = (q, delay) => $$(plan, q).forEach((p) => { p.setAttribute('pathLength', 1); run(p, [{ strokeDasharray: '1 1', strokeDashoffset: 1 }, { strokeDasharray: '1 1', strokeDashoffset: 0 }], MS.draw, CARRY, delay); });
    line('.join', 260); line('.swap', 420); line('.clash', 560);
    rise($$(plan, '.pill'), 560, 140, 0);
  }

  function pick(root, was) {
    const word = $(root, '.node.picked > span');
    carry($(root, '.node.picked > .bg'), was.picked, 0, 320);
    if (word && !calm()) run(word, [{ color: getComputedStyle(root).color }, { color: '#fff' }], 100, 'linear', 90);
    rise($$(root, '.panel > *'), 0, 22, 8);
  }

  // What to play when the page goes from one state to the next.
  function change(root, from, to, was) {
    if (to.page !== from.page) return turn(root, from, to, was);
    if (to.page === 'start') { carry($(root, '.places .under'), was.under, 0, 360); return rise($$(root, '.ready li').slice(0, 2), 0, 30, 6); }
    if (to.page === 'decisions') return to.view !== from.view ? draw(root) : to.id !== from.id ? pick(root, was) : undefined;
    if (to.page !== 'board') return;
    if (to.state === from.state) return to.answer && !from.answer ? settled(root, was) : unsettled(root, was);
    switch (to.state) {
      case 'talk': ghost(was.title); land(root, was.rows); rise([$(root, '.point .n'), $(root, '.point h1')]); return talk(root);
      case 'redis': ghost(was.title); ghost(was.number); ghost(was.slot); land(root, was.rows); rise([$(root, '.point .n'), $(root, '.point h1')]); return talk(root);
      case 'asking': if (from.state === 'talk') { heard(root, was); return ask(root, 420); } break;
      case 'hand': if (from.state === 'redis') return hand(root, was); break;
      case 'speaking': return speak(root, was);
      case 'said': ghost(was.slot); return run($(root, '.slot > .bg'), [{ opacity: 0 }, { opacity: 1 }], 200, 'linear');
    }
    ghost(was.word); ghost(was.title);
    rise([$(root, '.agent .state'), $(root, '.agent .who'), $(root, '.point h1, .point .sum')], 0, 30);
    return ask(root, 80);
  }

  // One screen turning into another. What is the same thing on both travels, and the rest comes up around it.
  function turn(root, from, to, was) {
    if (calm()) return run(root, [], 0);
    carry($(root, '.side > .bg'), was.side, 0, 360);
    const parts = to.page === 'board' ? $$(root, '.agent > div, .point > *, .talk, .skip, .rec header, .rows') : $$(root, '.stage > :not(.the-title):not(.scroll):not(.bar), .rail > :not(.bg)');
    rise(parts, 60, 30);
    const title = $(root, '.the-title');
    if (title && to.page !== 'board') carryWords(title, was.theTitle);
    if (title && !was.theTitle.length && to.page === 'decision') rise([title]);
    if (from.page === 'start' && to.page === 'board') {
      const face = $(root, '.agent .face');
      ghost(was.slot, face.getBoundingClientRect());
      run(face, [{ opacity: 0, transform: 'scale(.86)' }, { opacity: 1, transform: 'none' }], MS.arrive, ARRIVE, 240);
    } else if (to.page === 'board') ask(root, 80);
    if (to.page === 'decisions') draw(root);
  }

  // ---- voice clips: the picture of a clip playing, in step with its words
  let clip = null;
  function stop() {
    if (!clip) return;
    clearInterval(clip.timer);
    clip.box.classList.remove('is-playing');
    $(clip.box, '.play').setAttribute('aria-label', 'Play the clip');
    clip = null;
  }
  function play(box) {
    const same = clip && clip.box === box;
    stop();
    if (same) return;
    const length = Number(box.dataset.length), group = box.closest('[data-clip]');
    const words = group ? $$(group, '[data-at]') : [];
    let at = Number(box.dataset.from || 0);
    if (at >= length) at = 0;
    const show = () => {
      box.dataset.from = at;
      $(box, '.track i').style.transform = `scaleX(${at / length})`;
      $(box, '[data-now]').textContent = `0:${String(Math.floor(at)).padStart(2, '0')}`;
      words.forEach((w) => w.classList.toggle('later', at < length && Number(w.dataset.at) > at));
    };
    box.classList.add('is-playing');
    $(box, '.play').setAttribute('aria-label', 'Pause the clip');
    clip = { box, timer: setInterval(() => { at = Math.min(length, at + 0.1); show(); if (at >= length) stop(); }, 100) };
    show();
  }

  return { before: (root) => remember(before(root)), change, play, stop };
})();
