// Starts the app on a free port with an empty database of its own.
import { after } from 'node:test';
import pg from 'pg';
import { settings } from '../src/settings.js';

const name = `orders_test_${process.pid}`;
const admin = new pg.Client(settings.database);
await admin.connect();
await admin.query(`CREATE DATABASE ${name}`);

settings.database.database = name;
const { db, createTables } = await import('../src/db.js');
const { app } = await import('../src/app.js');
await createTables();
const server = app.listen(0, '127.0.0.1');
await new Promise((ready) => server.once('listening', ready));

after(async () => {
  server.closeAllConnections();
  server.close();
  await db.end();
  await admin.query(`DROP DATABASE ${name} WITH (FORCE)`);
  await admin.end();
});

export { db };

// A browser of one person: it keeps its cookie between calls.
export function browser() {
  return {
    cookie: '',
    async send(method, path, body) {
      const answer = await fetch(`http://127.0.0.1:${server.address().port}${path}`, {
        method,
        redirect: 'manual',
        headers: { 'Content-Type': 'application/json', Cookie: this.cookie },
        body: body && JSON.stringify(body),
      });
      const [set] = answer.headers.getSetCookie();
      if (set) this.cookie = set.split(';')[0];
      const text = await answer.text();
      const isJson = answer.headers.get('content-type')?.includes('json');
      return { status: answer.status, headers: answer.headers, body: isJson ? JSON.parse(text) : text };
    },
  };
}

export async function loggedIn(name) {
  const person = browser();
  await person.send('POST', '/api/signup', { name, password: 'a long password' });
  return person;
}
