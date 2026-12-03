import { Router } from 'express';
import { db } from '../db.js';
import { readText } from '../read-text.js';

export const orders = Router();

// Each status an order can move to, and the one it has to come from.
const comesFrom = new Map([
  ['packed', 'new'],
  ['sent', 'packed'],
]);

orders.get('/', async (req, res) => {
  const { rows } = await db.query('SELECT * FROM orders ORDER BY id DESC');
  res.json(rows);
});

orders.post('/', async (req, res) => {
  const customer = readText(req.body?.customer, 100);
  const items = readText(req.body?.items, 500);
  if (!customer || !items) {
    return res.status(400).json({ error: 'Type the customer and what they ordered.' });
  }
  const { rows } = await db.query(
    'INSERT INTO orders (customer, items) VALUES ($1, $2) RETURNING *',
    [customer, items],
  );
  res.status(201).json(rows[0]);
});

orders.patch('/:id', async (req, res) => {
  const id = /^\d{1,9}$/.test(req.params.id) ? Number(req.params.id) : 0;
  const status = req.body?.status;
  if (!comesFrom.has(status)) {
    return res.status(400).json({ error: 'An order can be moved to packed or sent.' });
  }
  const changed = await db.query(
    'UPDATE orders SET status = $1 WHERE id = $2 AND status = $3 RETURNING *',
    [status, id, comesFrom.get(status)],
  );
  if (changed.rowCount) return res.json(changed.rows[0]);

  const { rows } = await db.query('SELECT status FROM orders WHERE id = $1', [id]);
  if (!rows.length) return res.status(404).json({ error: 'There is no such order.' });
  res.status(409).json({ error: `Order ${id} is ${rows[0].status}, so it can't be moved to ${status}.` });
});
