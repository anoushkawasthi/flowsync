// The settings come from the environment, or from the file .env if there is one.
import { existsSync } from 'node:fs';

if (existsSync('.env')) process.loadEnvFile();

export const settings = {
  port: Number(process.env.PORT || 3000),
  database: {
    host: '127.0.0.1',
    port: Number(process.env.DB_PORT || 5433),
    user: 'orders',
    password: 'orders',
    database: 'orders',
  },
};
