// Passwords are stored as "salt:hash", made with scrypt.
import { randomBytes, scrypt, timingSafeEqual } from 'node:crypto';
import { promisify } from 'node:util';

const scryptHash = promisify(scrypt);

export async function hashPassword(password) {
  const salt = randomBytes(16).toString('hex');
  const hash = await scryptHash(password, salt, 64);
  return `${salt}:${hash.toString('hex')}`;
}

export async function isRightPassword(password, stored) {
  const [salt, hash] = stored.split(':');
  return timingSafeEqual(await scryptHash(password, salt, 64), Buffer.from(hash, 'hex'));
}
