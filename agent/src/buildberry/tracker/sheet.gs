const SECRET = '{secret}';
const VERSION = 3;

const JOBS = {
  name: 'Jobs',
  columns: {
    'Done': 70, 'Product': 130, 'Team': 130, 'Assigned to': 130, 'Priority': 90, 'Task': 380,
    'Due date': 110, 'Date delivered': 130, 'Remarks': 300, 'ID': 100,
  },
  days: ['Due date', 'Date delivered'],
  lists: ['Product', 'Team', 'Assigned to', 'Priority'],
  link: 'Remarks',
};
const DECISIONS = {
  name: 'Decisions',
  columns: { 'Decision': 400, 'Why': 380, 'Who': 130, 'When': 110, 'State': 160, 'Link': 300, 'ID': 100 },
  days: ['When'],
  lists: [],
  link: 'Link',
};
const MOST_LETTERS = 2000; // that are read in one cell of a typed decision
const MOST_TYPED = 20; // rows that are handed over at once
const LISTS = 'Lists';
const MEMORY = 'Memory';
const PLANNING = 'planning doc';

const DARK_GREEN = '#1b4d2e';
const LIGHT_GREEN = '#edf6ef';
const COLOURS = [
  ['#d3e3fd', '#0b3d91'], ['#e6d7f7', '#4a1d7a'], ['#ffe5c2', '#7a4100'],
  ['#c9ecec', '#0c5257'], ['#fbd5e5', '#8a1346'], ['#e3e8b8', '#4d5600'],
];
const URGENT_FIRST = [['#f8cfcb', '#8c1d18'], ['#ffe7a8', '#6b4b00'], ['#d5ecd9', '#1b4d2e']];
const STATES = {
  'Final': ['#d5ecd9', '#1b4d2e'],
  'Replaced': ['#e4e4e4', '#4a4a4a'],
  'Needs another look': ['#ffe7a8', '#6b4b00'],
  'Undone': ['#e4e4e4', '#4a4a4a'],
};

function setup() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(20000)) throw problem('busy', 'The sheet is busy. Run setup again.');
  try {
    const file = SpreadsheetApp.getActive();
    const memory = setupTabs(file);
    planningDoc(file, memory);
    console.log('The sheet and planning doc are ready. Go on with the next step.');
  } finally {
    try { SpreadsheetApp.flush(); } finally { lock.releaseLock(); }
  }
}

function setupTabs(file) {
  const before = file.getSheets();
  if (!file.getSheetByName(MEMORY)) {
    const tab = file.insertSheet(MEMORY);
    tab.getRange(1, 1, 1, 2).setValues([['What was written into each row. Please leave this tab alone.', '']]);
    tab.hideSheet();
  }
  const memory = readMemory(file);
  if (!findTab(file, memory, LISTS)) remember(memory, 'tab ' + LISTS, { tab: makeLists(file).getSheetId() });
  for (const table of [JOBS, DECISIONS]) {
    if (!findTab(file, memory, table.name)) {
      remember(memory, 'tab ' + table.name, { tab: makeTable(file, table).getSheetId() });
    }
  }
  if (before.length === 1 && before[0].getLastRow() === 0) file.deleteSheet(before[0]);
  file.setActiveSheet(findTab(file, memory, JOBS.name));
  return memory;
}

function makeLists(file) {
  const tab = file.insertSheet(LISTS);
  tab.getRange(1, 1, 1, JOBS.lists.length).setValues([JOBS.lists])
    .setBackground(DARK_GREEN).setFontColor('#ffffff').setFontWeight('bold');
  tab.setFrozenRows(1);
  JOBS.lists.forEach((name, i) => {
    tab.setColumnWidth(i + 1, 160);
    file.setNamedRange(rangeName(name), tab.getRange(2, i + 1, 199, 1));
  });
  tab.getRange(2, JOBS.lists.indexOf('Priority') + 1, 3, 1).setValues([['P1'], ['P2'], ['P3']]);
  return tab;
}

function makeTable(file, table) {
  const names = Object.keys(table.columns);
  const tab = file.insertSheet(table.name, table === JOBS ? 0 : 1);
  const rows = tab.getMaxRows();
  const all = tab.getRange(1, 1, rows, names.length);
  all.setVerticalAlignment('middle').setWrap(true);
  all.applyRowBanding(SpreadsheetApp.BandingTheme.LIGHT_GREY, true, false)
    .setHeaderRowColor(DARK_GREEN).setFirstRowColor('#ffffff').setSecondRowColor(LIGHT_GREEN);
  tab.getRange(1, 1, 1, names.length).setValues([names]).setFontColor('#ffffff').setFontWeight('bold');
  all.createFilter();
  tab.setFrozenRows(1);

  const rules = [];
  const colour = (cells, formula, [back, text]) => rules.push(SpreadsheetApp.newConditionalFormatRule()
    .whenFormulaSatisfied(formula).setBackground(back).setFontColor(text).setRanges([cells]).build());
  names.forEach((name, i) => {
    const cells = tab.getRange(2, i + 1, rows - 1, 1);
    const first = String.fromCharCode(65 + i) + '2';
    tab.setColumnWidth(i + 1, table.columns[name]);
    if (table.days.includes(name)) cells.setNumberFormat('d mmm yyyy');
    if (table.lists.includes(name)) {
      const list = rangeName(name);
      const colours = name === 'Priority' ? URGENT_FIRST : COLOURS;
      cells.setDataValidation(SpreadsheetApp.newDataValidation()
        .requireValueInRange(file.getRangeByName(list), true).setAllowInvalid(true).build());
      cells.setHorizontalAlignment('center');
      colours.forEach((pair, place) => colour(cells,
        `=AND(${first}<>"",MOD(MATCH(${first},INDIRECT("${list}"),0)-1,${colours.length})=${place})`, pair));
    }
    if (name === 'State') {
      cells.setHorizontalAlignment('center');
      Object.keys(STATES).forEach((state) => colour(cells, `=${first}="${state}"`, STATES[state]));
    }
  });
  tab.setConditionalFormatRules(rules);
  tab.hideColumns(names.length);
  return tab;
}

function rangeName(list) {
  return list.replace(/ /g, '') + 'List';
}

/** Gives a job that somebody types in a checkbox too, and a typed decision the choice to make it final. */
function onEdit(event) {
  const tab = event.range.getSheet();
  const head = tab.getRange(1, 1, 1, Math.max(tab.getLastColumn(), 1)).getValues()[0];
  const typed = (name, other, offer) => {
    const column = head.indexOf(name) + 1;
    const to = head.indexOf(other) + 1;
    if (!column || !to || column < event.range.getColumn() || column > event.range.getLastColumn()) return;
    for (let row = Math.max(event.range.getRow(), 2); row <= event.range.getLastRow(); row += 1) {
      const cell = tab.getRange(row, to);
      if (tab.getRange(row, column).getValue() !== '' && cell.getValue() === '') offer(cell);
    }
  };
  typed('Task', 'Done', (cell) => cell.insertCheckboxes());
  typed('Decision', 'State', (cell) => cell.setDataValidation(SpreadsheetApp.newDataValidation()
    .requireValueInList(['Final'], true).setAllowInvalid(true).build()));
}

/** Somebody opened the address in a browser. */
function doGet() {
  return ContentService.createTextOutput('This is the right address. Give it to {product}.');
}

/** {product} sends what's new, and gets back what people have ticked. */
function doPost(event) {
  let answer;
  let body;
  try {
    body = JSON.parse(event.postData.contents);
    answer = take(body);
  } catch (error) {
    answer = body?.idea ? { problem: error.problem || 'planning' }
      : { problem: error.problem || 'script', note: String(error.message) };
  }
  answer.version = VERSION;
  return ContentService.createTextOutput(JSON.stringify(answer)).setMimeType(ContentService.MimeType.JSON);
}

function take(body) {
  if (body.secret !== SECRET) return { problem: 'secret' };
  const file = SpreadsheetApp.getActive();
  const writes = body.idea || body.jobs.length || body.decisions.length || body.people.length || body.forget_tests
    || body.claims?.length;
  if (!writes) return look(file, body);
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(20000)) return { problem: 'busy' };
  try {
    if (body.idea) {
      const answer = writeIdea(file, body.idea, body.forget_idea);
      SpreadsheetApp.flush();
      return answer;
    }
    const claimed = write(file, body);
    SpreadsheetApp.flush();
    return Object.assign(look(file, body), { claimed: claimed });
  } finally {
    lock.releaseLock();
  }
}

function planningFile(id) {
  try {
    const info = Drive.Files.get(id, { fields: 'parents,trashed', supportsAllDrives: true });
    return info.trashed ? null : info;
  } catch (error) {
    if (error.details?.code === 404 || /\bFile not found:/.test(error.message)) return null;
    throw error;
  }
}

function planningDoc(file, memory) {
  let { id, placed } = memory.entries.get(PLANNING) || {};
  let info = id ? planningFile(id) : null;
  if (info && placed) return id;
  const parent = Drive.Files.get(file.getId(), { fields: 'parents', supportsAllDrives: true }).parents?.[0];
  if (!info) {
    id = Docs.Documents.create({ title: `${file.getName()} Planning` }).documentId;
    remember(memory, PLANNING, { id });
    SpreadsheetApp.flush();
    info = Drive.Files.get(id, { fields: 'parents', supportsAllDrives: true });
  }
  if (parent && !info.parents?.includes(parent)) {
    Drive.Files.update({}, id, null, {
      addParents: parent, removeParents: info.parents?.join(','), fields: 'id', supportsAllDrives: true,
    });
  }
  remember(memory, PLANNING, { id, placed: true });
  SpreadsheetApp.flush();
  return id;
}

function writeIdea(file, idea, forget) {
  const memory = readMemory(file);
  const known = memory.entries.get(PLANNING);
  if (!known) throw problem('setup', '');
  const digest = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, idea.id, Utilities.Charset.UTF_8);
  const key = 'idea ' + Utilities.base64EncodeWebSafe(digest);
  const saved = memory.entries.get(key);
  if (forget && !idea.id.startsWith('test/')) throw problem('planning', '');
  const id = forget ? known.id : planningDoc(file, memory);
  if (forget && !planningFile(id)) return { removed: true };
  const url = `https://docs.google.com/document/d/${id}/edit`;
  if (!forget && saved?.doc === id) return { doc: url };

  const body = forget ? 'body(content)' : 'body(content(endIndex))';
  const doc = Docs.Documents.get(id, { fields: `revisionId,${body},namedRanges` });
  const writeControl = { requiredRevisionId: doc.revisionId };
  const marker = doc.namedRanges?.[key]?.namedRanges[0];
  const heading = [idea.day, plainIdeaText(idea.who || '').replace(/\n/g, ' ')].filter(Boolean).join(' · ');
  const meeting = idea.url ? '\nOpen meeting' : '';
  const text = `\n${heading}\n${plainIdeaText(idea.text)}${meeting}`;
  if (forget) {
    const removed = removeTestIdea(id, doc, marker, text, writeControl);
    if (removed && saved?.doc === id) memory.tab.deleteRow(saved.row);
    return { removed };
  }
  if (!marker) {
    const content = doc.body.content;
    const start = content[content.length - 1].endIndex - 1;
    const end = start + text.length;
    const range = (startIndex, endIndex) => ({ startIndex, endIndex });
    const style = (selection, namedStyleType) => ({
      updateParagraphStyle: { range: selection, paragraphStyle: { namedStyleType }, fields: 'namedStyleType' },
    });
    const requests = [
      { insertText: { location: { index: start }, text } },
      style(range(start + 1, end), 'NORMAL_TEXT'),
      style(range(start + 1, start + 1 + heading.length), 'HEADING_3'),
      { updateTextStyle: { range: range(start + 1, end), textStyle: {}, fields: 'link' } },
      { createNamedRange: { name: key, range: range(start, end) } },
    ];
    if (meeting) requests.push({ updateTextStyle: {
      range: range(end - meeting.length + 1, end), textStyle: { link: { url: idea.url } }, fields: 'link',
    } });
    Docs.Documents.batchUpdate({ writeControl, requests }, id);
  }
  remember(memory, key, { doc: id });
  return { doc: url };
}

function plainIdeaText(text) {
  return text.replace(/\r\n?/g, '\n').replace(/[\x00-\x08\x0b-\x1f\ue000-\uf8ff]/g, '');
}

function removeTestIdea(id, doc, marker, text, writeControl) {
  if (!marker) return true;
  if (marker.ranges?.length !== 1) return false;
  const range = marker.ranges[0];
  const found = doc.body.content.flatMap((item) => item.paragraph?.elements || [])
    .filter((run) => run.startIndex < range.endIndex && run.endIndex > range.startIndex)
    .map((run) => (run.textRun?.content || '').slice(
      Math.max(0, range.startIndex - run.startIndex), range.endIndex - run.startIndex,
    )).join('');
  if (found !== text) return false;
  Docs.Documents.batchUpdate({ writeControl, requests: [
    { deleteNamedRange: { namedRangeId: marker.namedRangeId } },
    { deleteContentRange: { range } },
  ] }, id);
  return true;
}

function write(file, body) {
  const memory = readMemory(file);
  const jobs = readTable(file, memory, JOBS);
  const decisions = readTable(file, memory, DECISIONS);
  const claimed = (body.claims || []).filter((item) => claim(memory, decisions, item, body.at)).map(({ id }) => id);
  body.jobs.forEach((item) => put(memory, jobs, item, body.at));
  body.decisions.forEach((item) => put(memory, decisions, item, body.at));
  addPeople(file, memory, body.people);
  if (body.forget_tests) forgetTests(memory, jobs);
  return claimed;
}

/**
 * Give a typed decision its ID, wherever its row is by now. Only a row that still says what the program has read gets it.
 * An ID that was given before counts as given, also when somebody has deleted the row since.
 */
function claim(memory, table, item, at) {
  if (memory.entries.has(item.id)) return true;
  let row = table.rows.get(item.id);
  if (!row) {
    const place = table.typed.findIndex((one) => Object.keys(item.row).every((name) => one.said[name] === item.row[name]));
    if (place < 0) return false;
    [row] = table.typed.splice(place, 1);
    table.tab.getRange(row.number, table.columns['ID']).setValue(item.id);
    table.rows.set(item.id, row);
  }
  const written = {};
  Object.keys(row.cells).forEach((name) => { written[name] = beginning(row.cells[name]); });
  const typed = Object.keys(written).filter((name) => written[name] !== '' && name !== 'State' && name !== 'ID');
  remember(memory, item.id, { written: written, typed: typed, struck: false, url: '', at: at });
  return true;
}

/** The first letters of a text. A letter that takes two places isn't cut in half. */
function beginning(text) {
  return text.length > MOST_LETTERS ? Array.from(text).slice(0, MOST_LETTERS).join('') : text;
}

/** What the program wants to know: the ticks it hasn't heard of, the decisions that were typed, and the dropdowns. */
function look(file, body) {
  const memory = readMemory(file);
  const jobs = readTable(file, memory, JOBS);
  const ticks = [];
  jobs.rows.forEach((row, id) => {
    const known = memory.entries.get(id);
    if (known && typeof row.done === 'boolean' && row.done !== known.done) ticks.push({ id: id, done: row.done });
  });
  const decisions = readTable(file, memory, DECISIONS);
  const answer = {
    sheet: file.getId(), decisions: decisions.tab.getSheetId(), ticks: ticks, lists: readLists(file, memory),
    typed: decisions.typed.slice(0, MOST_TYPED).map((row) => row.said),
  };
  if (body.read) {
    const row = jobs.rows.get(body.read);
    answer.row = row ? { done: row.done, cells: row.cells } : null;
  }
  return answer;
}

/** Put one job or decision into its row, wherever that is by now. */
function put(memory, table, item, at) {
  let known = memory.entries.get(item.id);
  let row = table.rows.get(item.id);
  if (known && (!row || at < known.at)) return; // somebody deleted the row, or newer news came first
  if (!row) {
    if (item.withdrawn) return;
    row = addRow(table, item);
  }
  if (!known) known = { written: Object.assign({}, row.cells), done: row.done, struck: false, url: '' };
  const last = (name) => known.written[name] || '';
  const names = Object.keys(item.cells).filter((name) => table.columns[name]);
  const untouched = names.every((name) => row.cells[name] === last(name)) && row.done === known.done;

  for (const name of names) {
    const link = name === table.link ? item.cells[name] : null;
    const wanted = link ? link.text : item.cells[name];
    const moved = link && link.url !== known.url;
    if (known.typed?.includes(name)) continue; // a person wrote it
    if (wanted === last(name) && !moved) continue;
    if (row.cells[name] !== last(name) && row.cells[name] !== wanted) continue; // edited by hand
    writeCell(table, row, name, wanted, link);
    known.written[name] = row.cells[name] = wanted;
    if (link) known.url = link.url;
  }
  if (typeof item.done === 'boolean' && typeof row.done === 'boolean') {
    if (typeof item.heard === 'boolean') known.done = item.heard;
    if (row.done === known.done && row.done !== item.done) {
      table.tab.getRange(row.number, table.columns['Done']).setValue(item.done);
      row.done = item.done;
    }
    if (row.done === item.done) known.done = item.done;
  }
  if (item.withdrawn !== known.struck && (known.struck || untouched)) {
    for (const name of names) {
      if (name === table.link) continue;
      table.tab.getRange(row.number, table.columns[name]).setFontLine(item.withdrawn ? 'line-through' : 'none');
    }
    known.struck = item.withdrawn;
  }
  known.at = at;
  remember(memory, item.id, known);
}

function addRow(table, item) {
  const number = Math.max(table.tab.getLastRow(), 1) + 1;
  if (number > table.tab.getMaxRows()) table.tab.insertRowsAfter(table.tab.getMaxRows(), 100);
  table.tab.getRange(number, table.columns['ID']).setValue(item.id);
  const row = { number: number, cells: {}, done: undefined };
  Object.keys(table.columns).forEach((name) => { row.cells[name] = ''; });
  if (table.columns['Done']) {
    table.tab.getRange(number, table.columns['Done']).insertCheckboxes();
    row.done = false;
  }
  table.rows.set(item.id, row);
  return row;
}

function writeCell(table, row, name, wanted, link) {
  const cell = table.tab.getRange(row.number, table.columns[name]);
  if (wanted === '') {
    cell.clearContent();
  } else if (link) {
    cell.setRichTextValue(SpreadsheetApp.newRichTextValue().setText(wanted).setLinkUrl(link.url).build());
  } else if (table.days.includes(name)) {
    cell.setValue(Utilities.parseDate(wanted, table.zone, 'yyyy-MM-dd'));
  } else {
    cell.setValue("'" + wanted); // with this mark it's always text, also when it starts like a formula
  }
}

function readTable(file, memory, table) {
  const tab = findTab(file, memory, table.name);
  if (!tab) throw problem('tab', table.name);
  const values = tab.getRange(1, 1, Math.max(tab.getLastRow(), 1), Math.max(tab.getLastColumn(), 1)).getValues();
  const zone = file.getSpreadsheetTimeZone();
  const columns = {};
  values[0].forEach((name, i) => { if (table.columns[name] && !columns[name]) columns[name] = i + 1; });
  for (const name of ['ID', table === JOBS ? 'Done' : 'Decision']) {
    if (!columns[name]) throw problem('column', `${name} on the tab ${tab.getName()}`);
  }
  const rows = new Map();
  const typed = [];
  values.forEach((row, i) => {
    const id = String(row[columns['ID'] - 1]);
    if (i === 0 || rows.has(id) || (!id && table !== DECISIONS)) return; // the first of two, if somebody copied a row
    const cells = {};
    Object.keys(columns).forEach((name) => {
      const value = row[columns[name] - 1];
      cells[name] = value instanceof Date ? Utilities.formatDate(value, zone, 'yyyy-MM-dd') : String(value);
    });
    const found = { number: i + 1, cells: cells, done: columns['Done'] ? row[columns['Done'] - 1] : undefined };
    if (id) rows.set(id, found);
    else if (isDecided(cells)) typed.push(Object.assign(found, { said: whatWasTyped(cells) }));
  });
  // A row that says the same as one that counts is a copy of it.
  const same = new Set([...rows.values()].filter(({ cells }) => cells['State'] === 'Final')
    .map(({ cells }) => cells['Decision']));
  const fresh = typed.filter(({ cells }) => !same.has(cells['Decision']) && same.add(cells['Decision']));
  return { tab: tab, zone: zone, columns: columns, rows: rows, typed: fresh, days: table.days, link: table.link };
}

/** Whether a typed row is finished: it has a decision in words, and its state is Final. */
function isDecided(cells) {
  return (cells['State'] || '').trim().toLowerCase() === 'final' && /[\p{L}\p{N}]/u.test(beginning(cells['Decision']));
}

function whatWasTyped(cells) {
  const said = (name) => beginning(cells[name] || '');
  return { decision: said('Decision'), why: said('Why'), who: said('Who'), when: said('When') };
}

function readLists(file, memory) {
  const tab = findTab(file, memory, LISTS);
  if (!tab) throw problem('tab', LISTS);
  const values = tab.getRange(1, 1, Math.max(tab.getLastRow(), 1), Math.max(tab.getLastColumn(), 1)).getDisplayValues();
  const lists = {};
  JOBS.lists.forEach((name) => {
    const column = values[0].indexOf(name);
    lists[name] = column < 0 ? [] : values.slice(1).map((row) => row[column].trim()).filter(Boolean);
  });
  return lists;
}

/** Names that are new go into the dropdown once. Somebody who takes one out isn't asked again. */
function addPeople(file, memory, people) {
  const known = memory.entries.get('people') || { names: [] };
  const there = readLists(file, memory)['Assigned to'];
  const added = people.filter((name) => !known.names.includes(name));
  if (!added.length) return;
  const tab = findTab(file, memory, LISTS);
  const column = tab.getRange(1, 1, 1, tab.getLastColumn()).getValues()[0].indexOf('Assigned to') + 1;
  if (!column) return;
  const values = tab.getRange(1, column, tab.getMaxRows(), 1).getValues();
  let last = values.length;
  while (last > 1 && values[last - 1][0] === '') last -= 1;
  added.filter((name) => !there.includes(name)).forEach((name, i) => {
    if (last + i < tab.getMaxRows()) tab.getRange(last + i + 1, column).setValue("'" + name);
  });
  remember(memory, 'people', { names: known.names.concat(added) });
}

function forgetTests(memory, jobs) {
  const tests = [...jobs.rows].filter(([id]) => id.startsWith('test/')).map(([, row]) => row.number);
  tests.sort((a, b) => b - a).forEach((number) => jobs.tab.deleteRow(number));
  const entries = [...memory.entries].filter(([id]) => id.startsWith('test/')).map(([, entry]) => entry.row);
  entries.sort((a, b) => b - a).forEach((number) => memory.tab.deleteRow(number));
}

/** What was written into each row is kept on a hidden tab, so a cell that's different was edited by hand. */
function readMemory(file) {
  const tab = file.getSheetByName(MEMORY);
  if (!tab) throw problem('setup', '');
  const entries = new Map();
  tab.getRange(1, 1, tab.getLastRow(), 2).getValues().forEach(([id, text], i) => {
    if (i > 0 && id !== '') entries.set(id, Object.assign(JSON.parse(text), { row: i + 1 }));
  });
  return { tab: tab, entries: entries, last: tab.getLastRow() };
}

function remember(memory, id, entry) {
  const before = memory.entries.get(id);
  const row = before ? before.row : (memory.last += 1);
  if (row > memory.tab.getMaxRows()) memory.tab.insertRowsAfter(memory.tab.getMaxRows(), 500);
  memory.tab.getRange(row, 1, 1, 2).setValues([[id, JSON.stringify(Object.assign({}, entry, { row: undefined }))]]);
  memory.entries.set(id, Object.assign(entry, { row: row }));
}

/** A tab that was renamed is found by its number. */
function findTab(file, memory, name) {
  const known = memory.entries.get('tab ' + name);
  const tabs = file.getSheets();
  return tabs.find((tab) => known && tab.getSheetId() === known.tab) || file.getSheetByName(name);
}

function problem(kind, note) {
  return Object.assign(new Error(note), { problem: kind });
}
