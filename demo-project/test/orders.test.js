import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';
import { browser, db, loggedIn } from './helper.js';

const asha = await loggedIn('Asha');
const add = async (customer, items) => (await asha.send('POST', '/api/orders', { customer, items })).body;
const statusOf = async (id) => (await db.query('SELECT status FROM orders WHERE id = $1', [id])).rows[0].status;

beforeEach(() => db.query('DELETE FROM orders'));

test('without a login nobody sees or changes an order', async () => {
  const order = await add('Imran', '2 kg basmati rice');
  for (const cookie of ['', 'session=made-up', 'session=%']) {
    const stranger = browser();
    stranger.cookie = cookie;
    const page = await stranger.send('GET', '/');
    assert.equal(page.status, 302);
    assert.equal(page.headers.get('location'), '/login');
    assert.equal((await stranger.send('GET', '/orders.html')).status, 404);
    assert.deepEqual((await stranger.send('GET', '/api/orders')).body, { error: 'Log in first.' });
    assert.equal((await stranger.send('GET', '/api/orders')).status, 401);
    assert.equal((await stranger.send('POST', '/api/orders', { customer: 'X', items: 'Y' })).status, 401);
    assert.equal((await stranger.send('PATCH', `/api/orders/${order.id}`, { status: 'packed' })).status, 401);
  }
  assert.equal((await db.query('SELECT 1 FROM orders')).rowCount, 1);
  assert.equal(await statusOf(order.id), 'new');
});

test('the list comes from the database, newest first', async () => {
  await db.query("INSERT INTO orders (customer, items, status) VALUES ('Imran', 'Tea', 'sent'), ('Neha', 'Soap', 'new')");
  const { body } = await asha.send('GET', '/api/orders');
  assert.deepEqual(body.map(({ customer, items, status }) => [customer, items, status]), [
    ['Neha', 'Soap', 'new'],
    ['Imran', 'Tea', 'sent'],
  ]);
  assert.ok(body[0].id > body[1].id);
});

test('an added order is new, and is kept as it was typed', async () => {
  const customer = '<b>Neha</b>';
  const answer = await asha.send('POST', '/api/orders', { customer: ` ${customer} `, items: '1 pressure cooker' });
  assert.equal(answer.status, 201);
  const { rows } = await db.query('SELECT customer, items, status FROM orders');
  assert.deepEqual(rows, [{ customer, items: '1 pressure cooker', status: 'new' }]);
});

test('an order needs a customer and what they ordered', async () => {
  for (const body of [undefined, {}, { customer: 'Neha' }, { customer: ' ', items: 'Soap' }, { customer: 'Neha', items: 5 }, { customer: 'N'.repeat(101), items: 'Soap' }]) {
    assert.equal((await asha.send('POST', '/api/orders', body)).status, 400);
  }
  assert.equal((await db.query('SELECT 1 FROM orders')).rowCount, 0);
});

test('an order goes from new to packed to sent', async () => {
  const { id } = await add('Imran', 'Tea');
  for (const status of ['packed', 'sent']) {
    const answer = await asha.send('PATCH', `/api/orders/${id}`, { status });
    assert.equal(answer.status, 200);
    assert.equal(answer.body.status, status);
    assert.equal(await statusOf(id), status);
  }
});

test('any other change of status is refused', async () => {
  const { id } = await add('Imran', 'Tea');
  const refused = async (status, code) => {
    const before = await statusOf(id);
    assert.equal((await asha.send('PATCH', `/api/orders/${id}`, { status })).status, code);
    assert.equal(await statusOf(id), before);
  };
  await refused('sent', 409);
  await refused('new', 400);
  await refused('lost', 400);
  await refused('constructor', 400);
  await refused(undefined, 400);
  await asha.send('PATCH', `/api/orders/${id}`, { status: 'packed' });
  await refused('packed', 409);
  await asha.send('PATCH', `/api/orders/${id}`, { status: 'sent' });
  await refused('packed', 409);
  await refused('sent', 409);

  for (const missing of ['999999', 'abc', '99999999999999999999']) {
    assert.equal((await asha.send('PATCH', `/api/orders/${missing}`, { status: 'packed' })).status, 404);
  }
});
