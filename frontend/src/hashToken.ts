export function readAndClearHashToken(): string {
  const raw = window.location.hash.replace(/^#/, '');
  const token = new URLSearchParams(raw).get('token') ?? '';
  if (window.location.hash) {
    window.history.replaceState({}, '', window.location.pathname + window.location.search);
  }
  return token;
}
