// The meeting agent's name. Every page takes it from here.
const AGENT = 'Nova';

// Made-up content for every page: one software team, its order management product, five meetings.

// every final decision, from all meetings
const DECISIONS = [
  { id: 'postgres', area: 'Data', title: 'Postgres is the only database', choice: 'Orders, customers and logins all live in one Postgres database.', why: 'The whole team knows it, and one database is simpler to back up and watch.', meeting: 'First planning', date: '5 Nov', clip: 18 },
  { id: 'search', area: 'Data', title: 'Search orders with Postgres', choice: 'Order search uses the search built into Postgres.', why: 'There are about 200,000 orders. A separate search server has nothing to speed up yet.', meeting: 'Order screen', date: '19 Nov', clip: 21, needs: ['postgres'] },
  { id: 'backup', area: 'Data', title: 'Back up the database every night', choice: 'A full copy at 2 am, kept for 30 days.', why: 'Traffic is lowest then, and customers can ask for data from the past month.', meeting: 'Testing and backups', date: '26 Nov', clip: 16, needs: ['postgres'] },
  { id: 'jwt', area: 'Login', title: 'Use JWT tokens for login', choice: 'The server hands out a token and stores nothing.', why: 'It was the quickest way to get login working.', meeting: 'Database and login', date: '12 Nov', clip: 14, replacedBy: 'sessions' },
  { id: 'sessions', area: 'Login', title: 'Keep login sessions in Postgres, not Redis', choice: 'Each login is a row in Postgres, deleted on logout.', why: 'It’s one less server to run. With tokens, logout didn’t work until the token ran out.', meeting: 'Login and API', date: '2 Dec', clip: 24, needs: ['postgres'], replaces: 'jwt' },
  { id: 'index', area: 'Login', title: 'Index user_id, with no query cache', choice: 'One index on user_id. No cache for now.', why: 'Login felt slow, and an index fixes it without another moving part.', meeting: 'Login and API', date: '2 Dec', clip: 19, needs: ['sessions'] },
  { id: 'email', area: 'Login', title: 'Log in with a work email', choice: 'Sign-up only accepts company domains.', why: 'It ties every account to a customer without a manual check.', meeting: 'Database and login', date: '12 Nov', clip: 17 },
  { id: 'rest', area: 'API', title: 'Use REST, not GraphQL', choice: 'Plain REST endpoints.', why: 'Our customers’ tools already use REST, and GraphQL is more than we need.', meeting: 'Login and API', date: '2 Dec', clip: 12 },
  { id: 'limit', area: 'API', title: 'Limit the API to 100 requests a minute', choice: 'Counted per customer, in middleware.', why: 'Without a limit, one customer’s script can slow everyone down.', meeting: 'Login and API', date: '2 Dec', clip: 15, needs: ['rest'], clash: 'refresh' },
  { id: 'refresh', area: 'API', title: 'Refresh the order list twice a second', choice: 'The dispatch screen asks for new orders every half second.', why: 'Dispatch needs new orders to show up at once.', meeting: 'Order screen', date: '19 Nov', clip: 20, clash: 'limit' },
  { id: 'server', area: 'Running it', title: 'Run everything on one server', choice: 'One server for the site, the API and the database.', why: 'It handles today’s traffic, and one person can look after it.', meeting: 'First planning', date: '5 Nov', clip: 22 },
  { id: 'compose', area: 'Running it', title: 'Start it all with Docker Compose', choice: 'One file starts every part.', why: 'A new teammate can run everything with one command.', meeting: 'Database and login', date: '12 Nov', clip: 13, needs: ['server'] },
  { id: 'tests', area: 'Team rules', title: 'Tests pass before a merge', choice: 'A red test stops the merge.', why: 'The order screen broke twice in one week.', meeting: 'Testing and backups', date: '26 Nov', clip: 18 },
  { id: 'approval', area: 'Team rules', title: 'One approval on every pull request', choice: 'One teammate approves. Nobody pushes straight to main.', why: 'A second pair of eyes on every change.', meeting: 'Login and API', date: '2 Dec', clip: 16 },
];
const CLASH = 'Twice a second is 120 requests a minute, over the limit of 100.';

// the meeting "Login and API", one entry per numbered place on the board
const ITEMS = [
  { kind: 'final', title: 'Keep login sessions in Postgres, not Redis', html: 'Keep login sessions in Postgres, <del>Redis</del>', open: 'sessions' },
  { kind: 'idea', title: 'Move to Vite' },
  { kind: 'final', title: 'Use REST, not GraphQL', html: 'Use REST, <del>GraphQL</del>' },
  { kind: 'job', title: 'Write the API docs', owner: 'Ishaan' },
  { kind: 'final', title: 'Limit the API to 100 requests a minute' },
  { kind: 'open', title: 'Deploy to Vercel or AWS Lambda?' },
  { kind: 'job', title: 'Set up tests in GitHub Actions', owner: 'Tara' },
  { kind: 'idea', title: 'Move login sessions to Redis' },
  { kind: 'final', title: 'One approval on every pull request' },
  { kind: 'final', title: 'Index user_id, with no query cache' },
  { kind: 'job', title: 'Add the index on user_id', owner: 'Kabir' },
  { kind: 'idea', title: 'Show the rate limit on the status page' },
];

const TALK = {
  limit: [['Meera', 'Haan, woh karna zaroori hai. Middleware mein daal denge, hundred requests per minute.'], ['Kabir', 'Theek hai, final.']],
  redis: [['Meera', 'Waise login thoda slow lag raha hai. Sessions ko Redis mein daal dein kya?'], ['Kabir', 'Hmm, Redis fast toh hoga. Kar dete hain.']],
  ask: [['Tara', `${AGENT}, humne API limit kitni rakhi thi?`]],
  tests: [['Tara', 'Tests main GitHub Actions mein laga dungi, kal tak ho jayega.'], ['Meera', 'Perfect.']],
};

const ALOUD = `“${AGENT} is an AI agent. It records this meeting and writes down our decisions. Is everyone okay with that?”`;
const ANSWER = 'Aapne 14:12 par sessions Postgres mein rakhe the, kyunki Redis ek extra server hai.';

// the clip on the decision page: who, words, from and to in seconds
const CLIP = [
  ['Kabir', 'Redis ke liye ek aur server monitor karna padega. Mujhe Postgres better lag raha hai, woh already hai.', 0, 7],
  ['Meera', 'Okay, final karte hain. Sessions Postgres mein, Redis nahi. Reason, ek server kam manage karna hai.', 8, 18],
  ['Kabir', 'Done. Jab tak ten thousand users se kam hain, tab tak yeh chalega.', 19, 24],
];

const PAST = [
  ['Testing and backups', 'Thu 26 Nov, 38 min', '2 final, 2 ideas, 1 open'],
  ['Order screen', 'Thu 19 Nov, 52 min', '2 final, 4 ideas, 2 open'],
  ['Database and login', 'Thu 12 Nov, 47 min', '3 final, 1 idea'],
  ['First planning', 'Thu 5 Nov, 44 min', '2 final, 5 ideas, 3 open'],
];
