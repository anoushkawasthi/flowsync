import { readFile } from 'node:fs/promises';
import pg from 'pg';
import { settings } from './settings.js';

export const db = new pg.Pool(settings.database);

// An idle connection that breaks is replaced by the next query.
db.on('error', (error) => console.error('Lost a database connection:', error.message));

export async function createTables() {
  await db.query(await readFile(new URL('schema.sql', import.meta.url), 'utf8'));
}
