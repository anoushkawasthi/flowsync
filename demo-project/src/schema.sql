CREATE TABLE IF NOT EXISTS users (
  id integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
  name text NOT NULL,
  password_hash text NOT NULL
);

-- "Asha" and "asha" are the same name.
CREATE UNIQUE INDEX IF NOT EXISTS users_name ON users (lower(name));

CREATE TABLE IF NOT EXISTS sessions (
  token_hash text PRIMARY KEY,
  user_id integer NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  expires_at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
  id integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (START WITH 1001),
  customer text NOT NULL,
  items text NOT NULL,
  status text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'packed', 'sent'))
);
