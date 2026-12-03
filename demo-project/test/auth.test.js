import assert from 'node:assert/strict';
import { test } from 'node:test';
import { browser, db, loggedIn } from './helper.js';

const password = 'a long password';

test('signing up logs you in, and the password is stored only as a hash', async () => {
  const asha = browser();
  assert.equal((await asha.send('POST', '/api/signup', { name: 'Asha', password })).status, 201);
  assert.equal((await asha.send('GET', '/api/orders')).status, 200);

  const { rows } = await db.query("SELECT * FROM users WHERE name = 'Asha'");
  assert.equal(rows.length, 1);
  assert.ok(!JSON.stringify(rows).includes(password));
});

test('signing up needs a free name and a password of 8 characters', async () => {
  await loggedIn('Ravi');
  for (const name of ['Ravi', 'ravi', ' RAVI ']) {
    const answer = await browser().send('POST', '/api/signup', { name, password });
    assert.equal(answer.status, 409);
    assert.equal(answer.body.error, 'That name is taken.');
  }
  const bad = [{}, { name: 'Neha' }, { name: ' ', password }, { name: 'Neha', password: 'short' }, { name: ['Neha'], password }];
  for (const body of bad) {
    assert.equal((await browser().send('POST', '/api/signup', body)).status, 400);
  }
});

test('the right password logs you in, a wrong one does not', async () => {
  await loggedIn('Farah');
  const farah = browser();
  for (const body of [{ name: 'Farah', password: 'a wrong password' }, { name: 'Nobody', password }, { name: 'Farah' }, undefined]) {
    const answer = await farah.send('POST', '/api/login', body);
    assert.equal(answer.status, 401);
    assert.equal(farah.cookie, '');
  }
  assert.equal((await farah.send('POST', '/api/login', { name: 'farah', password })).status, 200);
  assert.equal((await farah.send('GET', '/api/orders')).status, 200);
});

test('a login is a row in sessions with the hash of the token in the cookie', async () => {
  await db.query('DELETE FROM sessions');
  const kiran = browser();
  const answer = await kiran.send('POST', '/api/signup', { name: 'Kiran', password });
  const [cookie] = answer.headers.getSetCookie();
  assert.match(cookie, /HttpOnly/);
  assert.match(cookie, /SameSite=Lax/);

  const { rows } = await db.query('SELECT * FROM sessions');
  assert.equal(rows.length, 1);
  assert.ok(!JSON.stringify(rows).includes(kiran.cookie.split('=')[1]));
});

test('logging out deletes the session, and its old token opens nothing', async () => {
  const meera = await loggedIn('Meera');
  const otherBrowser = browser();
  await otherBrowser.send('POST', '/api/login', { name: 'Meera', password });
  const oldCookie = meera.cookie;
  const count = async () => (await db.query("SELECT 1 FROM sessions JOIN users ON users.id = user_id WHERE name = 'Meera'")).rowCount;
  assert.equal(await count(), 2);

  assert.equal((await meera.send('POST', '/api/logout')).status, 204);
  assert.equal(await count(), 1);
  assert.equal((await meera.send('GET', '/api/orders')).status, 401);
  meera.cookie = oldCookie;
  assert.equal((await meera.send('GET', '/api/orders')).status, 401);
  assert.equal((await otherBrowser.send('GET', '/api/orders')).status, 200);
});

test('a session that has run out opens nothing', async () => {
  const dev = await loggedIn('Dev');
  await db.query("UPDATE sessions SET expires_at = now() WHERE user_id = (SELECT id FROM users WHERE name = 'Dev')");
  assert.equal((await dev.send('GET', '/api/orders')).status, 401);
});
