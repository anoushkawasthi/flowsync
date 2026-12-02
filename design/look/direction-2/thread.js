// Draws the thread from Mulberry's note to the decision it's about. It leaves the note to the
// right, turns in the gutter between the pages, and ends at the lit line of the record.
const book = document.querySelector('.book');
function thread() {
  const from = document.querySelector('[data-thread-from]').getBoundingClientRect();
  const to = document.querySelector('.record .lit').getBoundingClientRect();
  const gap = document.querySelector('.leaf.right').getBoundingClientRect().left;
  const box = book.getBoundingClientRect();
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
  const range = document.createRange();
  range.selectNodeContents(document.querySelector('[data-thread-from]'));
  const first = range.getClientRects()[0];
  const y = first.top + first.height * 0.5 - box.top;
  const x = gap - 1.2 * rem;
  const end = to.top + to.height / 2 - box.top;
  document.querySelector('.thread path').setAttribute('d', `M${first.right + rem} ${y}H${x}V${end}H${gap}`);
}
document.fonts.ready.then(thread);
addEventListener('resize', thread);
