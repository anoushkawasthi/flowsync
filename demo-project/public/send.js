// Calls the API. Gives back its answer, or throws an error with a message to show.
export async function send(method, path, body) {
  const answer = await fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body && JSON.stringify(body),
  }).catch(() => {
    throw new Error("Can't reach the order tracker.");
  });
  const result = answer.status === 204 ? null : await answer.json();
  if (!answer.ok) throw Object.assign(new Error(result.error), { status: answer.status });
  return result;
}
