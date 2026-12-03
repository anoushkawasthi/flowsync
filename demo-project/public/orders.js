// The orders page. It asks the API for the orders every five seconds.
import { send } from './send.js';

const list = document.querySelector('#orders');
const empty = document.querySelector('#empty');
const problem = document.querySelector('#problem');
const nextStatus = { new: 'packed', packed: 'sent' };
let shown = '';
let lastAsked = 0;
let refreshFailed = false;

function element(tag, text, className = '') {
  const made = document.createElement(tag);
  made.textContent = text;
  made.className = className;
  return made;
}

function row(order) {
  const made = element('tr', '');
  const status = element('td', '', 'status');
  status.append(element('span', order.status, order.status));
  const step = element('td', '', 'step');
  const next = nextStatus[order.status];
  if (next) {
    const button = element('button', `Mark ${next}`, 'quiet');
    button.id = `next-${order.id}`;
    button.setAttribute('aria-label', `Mark order ${order.id} ${next}`);
    button.addEventListener('click', () => change('PATCH', `/api/orders/${order.id}`, { status: next }));
    step.append(button);
  }
  made.append(element('td', order.id, 'number'), element('td', order.customer, 'customer'));
  made.append(element('td', order.items, 'items'), status, step);
  return made;
}

function show(orders) {
  if (JSON.stringify(orders) === shown) return;
  shown = JSON.stringify(orders);
  const focused = document.activeElement.id;
  list.replaceChildren(...orders.map(row));
  if (focused) document.getElementById(focused)?.focus();
  empty.hidden = orders.length > 0;
}

function explain(error) {
  if (error.status === 401) location.href = '/login';
  else problem.textContent = error.message;
}

async function refresh() {
  const asked = ++lastAsked;
  try {
    const orders = await send('GET', '/api/orders');
    if (asked !== lastAsked) return; // A newer answer is on its way.
    show(orders);
    if (refreshFailed) problem.textContent = '';
    refreshFailed = false;
  } catch (error) {
    refreshFailed = true;
    explain(error);
  }
}

async function change(method, path, body) {
  problem.textContent = '';
  try {
    await send(method, path, body);
    await refresh();
    return true;
  } catch (error) {
    await refresh();
    explain(error);
    return false;
  }
}

document.querySelector('#add').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.target;
  if (await change('POST', '/api/orders', Object.fromEntries(new FormData(form)))) form.reset();
  form.elements.customer.focus();
});

document.querySelector('#logout').addEventListener('click', async () => {
  await send('POST', '/api/logout').then(() => { location.href = '/login'; }, explain);
});

refresh();
setInterval(refresh, 5000);
