// The login and sign-up pages.
import { send } from './send.js';

const form = document.querySelector('form');
const problem = form.querySelector('.problem');

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  problem.textContent = '';
  try {
    await send('POST', form.dataset.sendTo, Object.fromEntries(new FormData(form)));
    location.href = '/';
  } catch (error) {
    problem.textContent = error.message;
  }
});
