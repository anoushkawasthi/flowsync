// Text that someone typed, without the spaces around it. Empty if it's missing, too long or not text.
export function readText(value, longest) {
  const text = typeof value === 'string' ? value.trim() : '';
  return text.length <= longest && !text.includes('\0') ? text : '';
}
