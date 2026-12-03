// The cookie that holds the session's token.
import { SESSION_DAYS } from './sessions.js';

const options = { httpOnly: true, sameSite: 'lax' };

export function readToken(req) {
  return /(?:^|; )session=([\w-]+)/.exec(req.headers.cookie ?? '')?.[1] ?? '';
}

export function setToken(res, token) {
  res.cookie('session', token, { ...options, maxAge: SESSION_DAYS * 24 * 60 * 60 * 1000 });
}

export function clearToken(res) {
  res.clearCookie('session', options);
}
