// A stand-in for Google: a spreadsheet in memory, and the address that Google gives a script that's deployed as a web
// app. The script is the real one. It prints its address, and runs until its input is closed.
//
//   node google.mjs <the script>

import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import vm from 'node:vm';

const DAY = 24 * 3600 * 1000;
const ZONE_MS = 5.5 * 3600 * 1000; // Asia/Kolkata

// What Sheets makes of what's put into a cell, the same as if somebody had typed it
function typed(value) {
  if (typeof value !== 'string') return { value };
  if (value.startsWith("'")) return { value: value.slice(1) };
  if (value.startsWith('=') && value.length > 1) return { value: '#FORMULA', formula: value };
  if (/^[+-]?\d+([.,]\d+)?%?$/.test(value)) return { value: parseFloat(value) };
  if (/^(true|false)$/i.test(value)) return { value: value.toLowerCase() === 'true' };
  if (/^\d{4}-\d\d?-\d\d?$|^\d\d?[/.-]\d\d?([/.-]\d+)?$/.test(value)) return { value: new Date(value) };
  return { value };
}

const chain = (target, names) => {
  for (const name of names) target[name] = (...given) => { target[`$${name}`] = given; return target; };
  return target;
};

class Range {
  constructor(tab, row, column, rows = 1, columns = 1) {
    if (!(row >= 1 && column >= 1 && rows >= 1 && columns >= 1)) throw new Error('The coordinates are outside the sheet');
    if (row + rows - 1 > tab.maxRows || column + columns - 1 > 26) throw new Error('The range is outside the sheet');
    Object.assign(this, { tab, row, column, rows, columns });
  }
  *cells() {
    for (let r = 0; r < this.rows; r += 1) {
      for (let c = 0; c < this.columns; c += 1) yield [this.tab.cell(this.row + r, this.column + c), r, c];
    }
  }
  style(name, value) { for (const [cell] of this.cells()) cell[name] = value; return this; }
  getRow() { return this.row; }
  getColumn() { return this.column; }
  getLastRow() { return this.row + this.rows - 1; }
  getLastColumn() { return this.column + this.columns - 1; }
  getSheet() { return this.tab; }
  getValues() {
    const all = Array.from({ length: this.rows }, () => Array(this.columns).fill(''));
    for (const [cell, r, c] of this.cells()) all[r][c] = cell.value ?? '';
    return all;
  }
  getValue() { return this.getValues()[0][0]; }
  getDisplayValues() { return this.getValues().map((row) => row.map(String)); }
  setValues(values) {
    if (values.length !== this.rows || values.some((row) => row.length !== this.columns)) throw new Error('wrong size');
    for (const [cell, r, c] of this.cells()) Object.assign(cell, { link: null, formula: null }, typed(values[r][c]));
    return this;
  }
  setValue(value) { return this.setValues(Array.from({ length: this.rows }, () => Array(this.columns).fill(value))); }
  clearContent() { return this.setValue(''); }
  setRichTextValue({ text, link }) {
    for (const [cell] of this.cells()) Object.assign(cell, { value: text, link, formula: null });
    return this;
  }
  insertCheckboxes() { return this.style('checkbox', true).setValue(false); }
  setFontLine(line) { return this.style('line', line); }
  setBackground(colour) { return this.style('background', colour); }
  setFontColor(colour) { return this.style('colour', colour); }
  setFontWeight(weight) { return this.style('weight', weight); }
  setNumberFormat(format) { return this.style('format', format); }
  setDataValidation(rule) { return this.style('rule', rule); }
  setVerticalAlignment() { return this; }
  setHorizontalAlignment() { return this; }
  setWrap() { return this; }
  applyRowBanding() {
    this.tab.banding = chain({}, ['setHeaderRowColor', 'setFirstRowColor', 'setSecondRowColor']);
    return this.tab.banding;
  }
  createFilter() {
    if (this.tab.filter) throw new Error('This sheet already has a filter');
    this.tab.filter = this;
  }
}

class Tab {
  constructor(name, id) {
    Object.assign(this, { name, id, rows: new Map(), maxRows: 1000, hidden: false, hiddenColumns: [], frozen: 0 });
    this.rules = [];
  }
  cell(row, column) {
    if (!this.rows.has(row)) this.rows.set(row, new Map());
    const cells = this.rows.get(row);
    if (!cells.has(column)) cells.set(column, {});
    return cells.get(column);
  }
  filled() {
    const found = [];
    for (const [row, cells] of this.rows) {
      for (const [column, cell] of cells) if ((cell.value ?? '') !== '') found.push([row, column]);
    }
    return found;
  }
  getSheetId() { return this.id; }
  getName() { return this.name; }
  getRange(...place) { return new Range(this, ...place); }
  getLastRow() { return Math.max(0, ...this.filled().map(([row]) => row)); }
  getLastColumn() { return Math.max(0, ...this.filled().map(([, column]) => column)); }
  getMaxRows() { return this.maxRows; }
  insertRowsAfter(row, count) {
    if (row !== this.maxRows) throw new Error('not made up');
    this.maxRows += count;
  }
  deleteRow(gone) {
    const after = [...this.rows].filter(([row]) => row !== gone);
    this.rows = new Map(after.map(([row, cells]) => [row > gone ? row - 1 : row, cells]));
    this.maxRows -= 1;
  }
  hideSheet() { this.hidden = true; }
  hideColumns(column) { this.hiddenColumns.push(column); }
  setFrozenRows(count) { this.frozen = count; }
  setColumnWidth() {}
  setConditionalFormatRules(rules) { this.rules = rules; }
}

class File {
  constructor() { this.tabs = [new Tab('Sheet1', 0)]; this.named = {}; }
  getId() { return 'made-up-sheet'; }
  getName() { return 'Orchard jobs'; }
  getSpreadsheetTimeZone() { return 'Asia/Kolkata'; }
  getSheets() { return [...this.tabs]; }
  getSheetByName(name) { return this.tabs.find((tab) => tab.name === name) ?? null; }
  insertSheet(name, place = this.tabs.length) {
    if (this.getSheetByName(name)) throw new Error(`A sheet with the name "${name}" already exists`);
    const tab = new Tab(name, 1000 + this.tabs.length * 7);
    this.tabs.splice(place, 0, tab);
    return tab;
  }
  deleteSheet(tab) { this.tabs = this.tabs.filter((one) => one !== tab); }
  setActiveSheet() {}
  setNamedRange(name, range) { this.named[name] = range; }
  getRangeByName(name) { return this.named[name] ?? null; }
}

let file = new File();
let locked = false;
let held = false;
const day = (date) => new Date(date.getTime() + ZONE_MS).toISOString().slice(0, 10);
const docs = new Map();
let made = 0;
let docTrouble = null;

function driveFile(id) {
  if (id === file.getId()) return { id, parents: ['team-folder'], trashed: false };
  if (!docs.has(id)) throw new Error(`API call to drive.files.get failed with error: File not found: ${id}.`);
  return docs.get(id);
}

function editDoc(doc, start, end, text) {
  assert(start >= 1 && end >= start && end <= doc.text.length, 'outside the document');
  const delta = text.length - (end - start);
  for (const range of [...Object.values(doc.markers).flatMap((marker) => marker.ranges), ...doc.styles]) {
    if (start >= range.endIndex) continue;
    range.startIndex = range.startIndex >= end ? range.startIndex + delta : Math.min(range.startIndex, start);
    range.endIndex = range.endIndex >= end ? range.endIndex + delta : start + text.length;
  }
  doc.text = doc.text.slice(0, start - 1) + text + doc.text.slice(end - 1);
}

const Drive = {
  Files: {
    get(id) {
      const { parents, trashed } = driveFile(id);
      return { parents, trashed };
    },
    update(body, id, blob, { addParents, removeParents }) {
      assert(held);
      const doc = driveFile(id);
      assert.equal(removeParents, doc.parents.join(','));
      doc.parents = [addParents];
      return { id };
    },
  },
};

function droppedSave() {
  throw new Error('No confirmation for made-up-secret at /macros/s/made-up/exec');
}

const Docs = {
  Documents: {
    create({ title }) {
      assert(held);
      const id = `planning-${++made}`;
      docs.set(id, { id, title, text: '\n', parents: ['root'], trashed: false, revision: 1, markers: {}, styles: [] });
      return { documentId: id, title };
    },
    get(id, { fields }) {
      const doc = driveFile(id);
      let index = 1;
      const content = doc.text.match(/[^\n]*\n/g).map((text) => {
        const startIndex = index;
        index += text.length;
        if (fields.includes('content(endIndex)')) return { endIndex: index };
        const run = { startIndex, endIndex: index, textRun: { content: text } };
        return { startIndex, endIndex: index, paragraph: { elements: [run] } };
      });
      const namedRanges = Object.fromEntries(Object.entries(doc.markers).map(([name, marker]) => (
        [name, { namedRanges: [structuredClone(marker)] }]
      )));
      return { revisionId: String(doc.revision), body: { content }, namedRanges };
    },
    batchUpdate({ writeControl, requests }, id) {
      assert(held);
      if (docTrouble === 'before save') droppedSave();
      const doc = structuredClone(driveFile(id));
      assert.equal(writeControl.requiredRevisionId, String(doc.revision));
      for (const request of requests) {
        const [name, fields] = Object.entries(request)[0];
        switch (name) {
          case 'insertText':
            editDoc(doc, fields.location.index, fields.location.index, fields.text);
            break;
          case 'updateParagraphStyle':
          case 'updateTextStyle':
            assert(fields.range.startIndex < fields.range.endIndex && fields.range.endIndex <= doc.text.length);
            doc.styles.push({ ...fields.range, heading: fields.paragraphStyle?.namedStyleType, url: fields.textStyle?.link?.url });
            break;
          case 'createNamedRange':
            assert(!doc.markers[fields.name]);
            doc.markers[fields.name] = { namedRangeId: fields.name, ranges: [{ ...fields.range }] };
            break;
          case 'deleteNamedRange':
            delete doc.markers[fields.namedRangeId];
            break;
          case 'deleteContentRange':
            doc.styles = doc.styles.filter((style) => (
              style.startIndex < fields.range.startIndex || style.endIndex > fields.range.endIndex
            ));
            editDoc(doc, fields.range.startIndex, fields.range.endIndex, '');
            break;
          default:
            throw new Error(`Unknown document request: ${name}`);
        }
      }
      doc.revision += 1;
      docs.set(id, doc);
      if (docTrouble === 'after save') droppedSave();
    },
  },
};

const services = {
  Date,
  console: { log() {} },
  Drive,
  Docs,
  SpreadsheetApp: {
    BandingTheme: { LIGHT_GREY: 'LIGHT_GREY' },
    getActive: () => file,
    flush() {},
    newConditionalFormatRule() {
      const rule = chain({}, ['whenFormulaSatisfied', 'setBackground', 'setFontColor', 'setRanges']);
      return Object.assign(rule, { build: () => rule });
    },
    newDataValidation() {
      const rule = chain({}, ['requireValueInRange', 'requireValueInList', 'setAllowInvalid']);
      return Object.assign(rule, { build: () => rule });
    },
    newRichTextValue() {
      const made = { setText(text) { made.text = text; return made; }, setLinkUrl(link) { made.link = link; return made; } };
      return Object.assign(made, { build: () => made });
    },
  },
  LockService: {
    getScriptLock: () => ({
      tryLock() {
        if (locked || held) return false;
        held = true;
        return true;
      },
      releaseLock() { held = false; },
    }),
  },
  Utilities: {
    DigestAlgorithm: { SHA_256: 'sha256' },
    Charset: { UTF_8: 'utf8' },
    computeDigest: (algorithm, text, charset) => createHash(algorithm).update(text, charset).digest(),
    base64EncodeWebSafe: (bytes) => bytes.toString('base64url'),
    formatDate: (date, zone, format) => {
      if (format !== 'yyyy-MM-dd' || zone !== 'Asia/Kolkata') throw new Error('not made up');
      return day(date);
    },
    parseDate: (text, zone, format) => {
      if (format !== 'yyyy-MM-dd' || zone !== 'Asia/Kolkata') throw new Error('not made up');
      return new Date(Date.parse(text) - ZONE_MS);
    },
  },
  ContentService: {
    MimeType: { JSON: 'JSON' },
    createTextOutput: (text) => ({ text, setMimeType() { return this; } }),
  },
};

function loadScript(source) {
  const context = vm.createContext({ ...services });
  vm.runInContext(source, context);
  return context;
}

let draft = loadScript(readFileSync(process.argv[2], 'utf-8'));
let live = draft;

// What a person does and sees
const people = {
  paste(source) { draft = loadScript(source); },
  setup() { draft.setup(); },
  deploy() { live = draft; },
  doc_trouble(kind) { docTrouble = kind; },
  docs: () => [...docs.values()].map(({ id, title, parents, text, trashed, revision, styles }) => ({
    id, title, parents, text, trashed, revision,
    headings: styles.filter((style) => style.heading === 'HEADING_3')
      .map(({ startIndex, endIndex }) => text.slice(startIndex - 1, endIndex - 1)),
    links: styles.filter((style) => style.url)
      .map(({ startIndex, endIndex, url }) => ({ text: text.slice(startIndex - 1, endIndex - 1), url })),
  })),
  edit_doc(id, before, after) {
    const doc = driveFile(id);
    const start = before ? doc.text.indexOf(before) + 1 : doc.text.length;
    assert(start > 0);
    editDoc(doc, start, start + before.length, after);
    doc.revision += 1;
  },
  remove_doc(id, trash) {
    if (trash) driveFile(id).trashed = true;
    else docs.delete(id);
  },
  see(name) {
    const tab = file.getSheetByName(name);
    const width = tab.getLastColumn();
    const heads = width ? tab.getRange(1, 1, 1, width).getValues()[0] : [];
    const rows = [];
    for (let number = 2; number <= tab.getLastRow(); number += 1) {
      const row = {};
      heads.forEach((head, i) => {
        const cell = tab.cell(number, i + 1);
        const isDay = Object.prototype.toString.call(cell.value) === '[object Date]';
        row[head] = isDay ? { day: day(cell.value) } : cell.value ?? '';
        if (cell.link) row[`${head} link`] = cell.link;
        if (cell.line === 'line-through') (row.struck ??= []).push(head);
        if (cell.checkbox) (row.boxes ??= []).push(head);
        if (cell.rule?.$requireValueInList) (row.offers ??= {})[head] = cell.rule.$requireValueInList[0];
      });
      rows.push(row);
    }
    return rows;
  },
  layout: () => file.tabs.map((tab) => ({
    name: tab.name,
    hidden: tab.hidden,
    frozen: tab.frozen,
    heads: tab.getLastColumn() ? tab.getRange(1, 1, 1, tab.getLastColumn()).getValues()[0] : [],
    hidden_columns: tab.hiddenColumns,
    filter: Boolean(tab.filter),
    head_colour: tab.banding?.$setHeaderRowColor[0] ?? null,
    lists: Array.from({ length: 10 }, (_, i) => tab.cell(2, i + 1).rule?.$requireValueInRange[0])
      .map((range) => (range ? range.getDisplayValues().map(([one]) => one).filter(Boolean) : null)),
    rules: tab.rules.length,
  })),
  edit(name, row, head, value) {
    const tab = file.getSheetByName(name);
    const column = tab.getRange(1, 1, 1, tab.getLastColumn()).getValues()[0].indexOf(head) + 1;
    const range = tab.getRange(row + 2, column);
    range.setValue(value);
    draft.onEdit({ range });
  },
  // Sheets sorts whole cells, with how they look
  sort(name, head) {
    const tab = file.getSheetByName(name);
    const column = tab.getRange(1, 1, 1, tab.getLastColumn()).getValues()[0].indexOf(head) + 1;
    const last = tab.getLastRow();
    const rows = [];
    for (let row = 2; row <= last; row += 1) { tab.cell(row, column); rows.push(tab.rows.get(row)); }
    const key = (cells) => String(cells.get(column).value ?? '') || '￿';
    rows.sort((a, b) => (key(a) < key(b) ? -1 : 1)).forEach((cells, i) => tab.rows.set(i + 2, cells));
  },
  move_column(name, from, to) {
    for (const cells of file.getSheetByName(name).rows.values()) {
      const row = Array.from({ length: 26 }, (_, i) => cells.get(i + 1) ?? {});
      row.splice(to, 0, ...row.splice(from, 1));
      row.slice(0, 26).forEach((cell, i) => cells.set(i + 1, cell));
    }
  },
  rename(name, to) { file.getSheetByName(name).name = to; },
  delete_row(name, row) { file.getSheetByName(name).deleteRow(row + 2); },
  copy_row(name, row) {
    const tab = file.getSheetByName(name);
    const cells = new Map([...tab.rows.get(row + 2)].map(([column, cell]) => [column, { ...cell }]));
    tab.rows.set(tab.getLastRow() + 1, cells);
  },
  new_file() { file = new File(); },
  lock(on) { locked = on; },
};

// Google's side of the network
let trouble = null;
let legacy = 0; // the version of an older script, or 0
let posts = 0;
const outputs = new Map();

const server = createServer((request, response) => {
  let body = '';
  request.on('data', (piece) => { body += piece; });
  request.on('end', () => {
    const { pathname, searchParams } = new URL(request.url, 'http://google');
    const send = (status, text, type = 'text/html') => {
      response.writeHead(status, { 'content-type': type }).end(text);
    };
    if (pathname === '/test') {
      const { name, given } = JSON.parse(body);
      try {
        const controls = { trouble: (kind) => { trouble = kind; }, legacy: (version) => { legacy = version; }, posts: () => posts };
        send(200, JSON.stringify((controls[name] ?? people[name])(...given) ?? null), 'application/json');
      } catch (error) {
        send(500, error.stack, 'text/plain');
      }
    } else if (pathname === '/macros/echo') {
      if (request.method !== 'GET' || body) return send(405, 'Method not allowed');
      const key = searchParams.get('user_content_key');
      const output = outputs.get(key);
      outputs.delete(key);
      send(output === undefined ? 404 : 200, output ?? 'Gone', 'application/json');
    } else if (pathname !== '/macros/s/made-up/exec') {
      send(404, '<title>Page not found</title>Sorry, unable to open the file at this time.');
    } else if (trouble === 'private') {
      send(401, '<title>Sign in</title>');
    } else if (trouble === 'down') {
      send(500, '<title>Error</title>We are sorry, a server error occurred.');
    } else {
      posts += 1;
      if (legacy) {
        const rowRequest = JSON.parse(body);
        delete rowRequest.claims;
        if (legacy === 1) {
          delete rowRequest.idea;
          delete rowRequest.forget_idea;
        }
        body = JSON.stringify(rowRequest);
      }
      const answer = JSON.parse(live.doPost({ postData: { contents: body } }).text);
      if (legacy) {
        answer.version = legacy;
        for (const name of ['typed', 'claimed', 'decisions']) delete answer[name];
      }
      if (trouble === 'hangs' || trouble === 'hangs once') { // the same, and the connection stays open
        if (trouble === 'hangs once') trouble = null;
        return undefined;
      }
      const claims = JSON.parse(body).claims?.length;
      if (trouble === 'lost' || (trouble === 'lost claims' && claims)) return request.socket.destroy();
      const key = `one-time-${posts}`;
      outputs.set(key, JSON.stringify(answer));
      response.writeHead(302, { location: `/macros/echo?user_content_key=${key}` }).end();
    }
    return undefined;
  });
});
server.listen(0, '127.0.0.1', () => console.log(`http://127.0.0.1:${server.address().port}`));
process.stdin.on('end', () => process.exit()).resume();
