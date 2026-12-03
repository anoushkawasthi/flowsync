import { app } from './app.js';
import { createTables } from './db.js';
import { settings } from './settings.js';

try {
  await createTables();
} catch (error) {
  console.error(`Can't use the database on port ${settings.database.port}: ${error.message || error.code}`);
  console.error('Start it with: docker compose up -d --wait db');
  process.exit(1);
}

app.listen(settings.port, '127.0.0.1', (error) => {
  if (error) throw error;
  console.log(`The order tracker is on http://localhost:${settings.port}`);
});
