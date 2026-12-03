// A login is one row in the Postgres table `sessions`.
// The browser holds a random token, and the table holds only its hash.
import { createHash, randomBytes } from 'node:crypto';
import { db } from '../db.js';

export const SESSION_DAYS = 7;

const hash = (token) => createHash('sha256').update(token).digest('hex');

export async function startSession(userId) {
  const token = randomBytes(32).toString('base64url');
  await db.query('DELETE FROM sessions WHERE expires_at <= now()');
  await db.query(
    'INSERT INTO sessions (token_hash, user_id, expires_at) VALUES ($1, $2, now() + make_interval(days => $3))',
    [hash(token), userId, SESSION_DAYS],
  );
  return token;
}

export async function isLoggedIn(token) {
  const { rowCount } = await db.query(
    'SELECT 1 FROM sessions WHERE token_hash = $1 AND expires_at > now()',
    [hash(token)],
  );
  return rowCount === 1;
}

export async function endSession(token) {
  await db.query('DELETE FROM sessions WHERE token_hash = $1', [hash(token)]);
}
