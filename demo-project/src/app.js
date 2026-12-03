import { fileURLToPath } from 'node:url';
import express from 'express';
import { requireLogin, requireLoginPage } from './auth/require-login.js';
import { auth } from './auth/routes.js';
import { orders } from './orders/routes.js';

const folder = (name) => fileURLToPath(new URL(`../${name}`, import.meta.url));
const page = (name) => (req, res) => res.sendFile(name, { root: folder('pages'), cacheControl: false });

export const app = express();
app.disable('x-powered-by');

app.use(express.static(folder('public')));
app.use((req, res, next) => {
  res.set('Cache-Control', 'no-store');
  res.set('Content-Security-Policy', "default-src 'self'");
  next();
});

app.get('/login', page('login.html'));
app.get('/signup', page('signup.html'));
app.get('/', requireLoginPage, page('orders.html'));

app.use('/api', express.json());
app.use('/api', auth);
app.use('/api/orders', requireLogin, orders);

app.use((req, res) => res.status(404).json({ error: 'There is nothing here.' }));

app.use((error, req, res, next) => {
  const status = error.status ?? 500;
  if (status === 500) console.error(error);
  res.status(status).json({ error: status === 500 ? 'Something went wrong.' : error.message });
});
