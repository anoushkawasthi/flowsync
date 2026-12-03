// Adds one made-up user and ten made-up orders, once.
import { hashPassword } from './auth/passwords.js';
import { createTables, db } from './db.js';

const user = { name: 'Asha', password: 'shop-demo' };
const orders = [
  ['Imran', '5 kg basmati rice, 1 kg toor dal', 'sent'],
  ['Neha', '2 packets of masala tea', 'sent'],
  ['Joseph', '1 litre coconut oil', 'sent'],
  ['Kavya', '1 steel tiffin box', 'sent'],
  ['Harpreet', '10 kg wheat flour, 1 kg jaggery', 'packed'],
  ['Farah', '6 bars of sandalwood soap', 'packed'],
  ['Dev', '3 litre pressure cooker', 'packed'],
  ['Lakshmi', '500 g filter coffee, 2 steel tumblers', 'new'],
  ['Arjun', '4 packets of glucose biscuits, 1 jar of mango pickle', 'new'],
  ['Meera', '2 cotton bedsheets', 'new'],
];

await createTables();
const added = await db.query(
  'INSERT INTO users (name, password_hash) VALUES ($1, $2) ON CONFLICT DO NOTHING',
  [user.name, await hashPassword(user.password)],
);
if (added.rowCount) {
  for (const order of orders) {
    await db.query('INSERT INTO orders (customer, items, status) VALUES ($1, $2, $3)', order);
  }
  console.log(`Added ${orders.length} orders. Log in as ${user.name} with the password ${user.password}`);
} else {
  console.log(`There is already a user called ${user.name}, so nothing was added.`);
}
await db.end();
