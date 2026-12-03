# Order tracker

A small web app for a shop's team. Everyone logs in to the same list of orders, adds new ones, and moves each order from new to packed to sent.

It runs on Node with Express, and keeps everything in Postgres.

## Run it

You need [Node](https://nodejs.org) 22 or newer, and [Docker](https://docs.docker.com/get-docker/) for the database.

```sh
npm install
docker compose up -d --wait db
npm run seed
npm start
```

Open http://localhost:3000 and log in as **Asha** with the password **shop-demo**, or sign up with a name of your own.

`npm run seed` adds Asha and ten made-up orders. Leave it out to start with an empty list.

**If a port is taken,** copy `.env.example` to `.env`, change `PORT` (the page) or `DB_PORT` (the database), and run the commands again.

**To stop,** press Ctrl+C and run `docker compose down`. The orders are kept. `docker compose down -v` deletes them too.

## Test it

With the database running:

```sh
npm test
```

The tests make a database of their own and delete it afterwards, so your orders stay as they are.

## Where things are

| Place | What it holds |
|---|---|
| `src/auth/` | Sign up, log in and log out |
| `src/auth/sessions.js` | Login sessions, kept in the Postgres table `sessions` |
| `src/orders/routes.js` | The orders API |
| `src/schema.sql` | The database's tables |
| `pages/` and `public/` | The pages, and their script and style |
| `test/` | The tests |

## The API

Everything is JSON. All of it except signing up and logging in needs the cookie that a login sets. Logging out is the exception to both: it works without the cookie, and answers 204 with no body.

| Address | What it does |
|---|---|
| `POST /api/signup` | Makes a user from `name` and `password`, and logs in |
| `POST /api/login` | Logs in with `name` and `password` |
| `POST /api/logout` | Ends the login |
| `GET /api/orders` | Lists the orders, newest first |
| `POST /api/orders` | Adds an order from `customer` and `items` |
| `PATCH /api/orders/:id` | Moves an order to the next `status`: `packed` or `sent` |

The orders page asks for the list every five seconds, so everyone sees the same orders.
