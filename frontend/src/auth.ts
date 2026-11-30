const LEGACY_KEYS = ['wattsentry-auth-v1', 'wattsentry-auth-v2'];

export function clearLegacySession(): void {
  for (const key of LEGACY_KEYS) {
    window.localStorage.removeItem(key);
  }
}
