import { readToken } from './cookie.js';
import { isLoggedIn } from './sessions.js';

// For the API: says no.
export async function requireLogin(req, res, next) {
  if (await isLoggedIn(readToken(req))) return next();
  res.status(401).json({ error: 'Log in first.' });
}

// For pages: goes to the login page.
export async function requireLoginPage(req, res, next) {
  if (await isLoggedIn(readToken(req))) return next();
  res.redirect('/login');
}
