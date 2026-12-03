const DRAFT_KEY = 'wattsentry.consultDraft';

export function writeConsultDraft(text: string): void {
  const value = text.trim();
  if (!value) return;
  try {
    window.sessionStorage.setItem(DRAFT_KEY, value);
  } catch {
    // 浏览器禁用存储时忽略，提问流程不因此中断
  }
}

export function readConsultDraft(): string {
  try {
    return window.sessionStorage.getItem(DRAFT_KEY)?.trim() ?? '';
  } catch {
    return '';
  }
}

export function clearConsultDraft(): void {
  try {
    window.sessionStorage.removeItem(DRAFT_KEY);
  } catch {
    // 忽略存储异常
  }
}

export function takeConsultDraft(): string {
  const value = readConsultDraft();
  if (value) clearConsultDraft();
  return value;
}
