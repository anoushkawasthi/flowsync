import { Router } from 'express';
import { db } from '../db.js';
import { readText } from '../read-text.js';
import { clearToken, readToken, setToken } from './cookie.js';
import { hashPassword, isRightPassword } from './passwords.js';
import { endSession, startSession } from './sessions.js';

export const auth = Router();

auth.post('/signup', async (req, res) => {
  const name = readText(req.body?.name, 50);
  const password = req.body?.password;
  if (!name) return res.status(400).json({ error: 'Type a name of up to 50 characters.' });
  if (typeof password !== 'string' || password.length < 8) {
    return res.status(400).json({ error: 'Use a password of at least 8 characters.' });
  }
  const { rows } = await db.query(
    'INSERT INTO users (name, password_hash) VALUES ($1, $2) ON CONFLICT DO NOTHING RETURNING id',
    [name, await hashPassword(password)],
  );
  if (!rows.length) return res.status(409).json({ error: 'That name is taken.' });
  setToken(res, await startSession(rows[0].id));
  res.status(201).json({ name });
});

auth.post('/login', async (req, res) => {
  const name = readText(req.body?.name, 50);
  const password = req.body?.password;
  const { rows } = await db.query('SELECT * FROM users WHERE lower(name) = lower($1)', [name]);
  const user = rows[0];
  if (!user || typeof password !== 'string' || !(await isRightPassword(password, user.password_hash))) {
    return res.status(401).json({ error: 'Wrong name or password.' });
  }
  setToken(res, await startSession(user.id));
  res.json({ name: user.name });
});

auth.post('/logout', async (req, res) => {
  await endSession(readToken(req));
  clearToken(res);
  res.status(204).end();
});
