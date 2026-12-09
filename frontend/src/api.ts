import type {
  ChatHistory,
  ChatThread,
  DocType,
  InterruptPayload,
  KnowledgeDocument,
  ProfileSummary,
  SourceMap,
  SuggestionResponse,
  TraceStep,
  UserSummary,
} from './types';

export const API_BASE = '/api/v1';

const CSRF_COOKIE = 'wattsentry_csrf';

interface ErrorEnvelope {
  code?: string;
  message?: string;
  request_id?: string;
  detail?: unknown;
  details?: unknown;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly requestId?: string,
    readonly code?: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

function errorText(error: ErrorEnvelope | null, fallback: string): string {
  if (typeof error?.message === 'string' && error.message) return error.message;
  if (typeof error?.detail === 'string' && error.detail) return error.detail;
  return fallback;
}

function readCookie(name: string): string | null {
  const prefix = `${name}=`;
  for (const item of document.cookie.split(';')) {
    const value = item.trim();
    if (value.startsWith(prefix)) {
      return decodeURIComponent(value.slice(prefix.length));
    }
  }
  return null;
}

async function ensureCsrfToken(): Promise<string> {
  const existing = readCookie(CSRF_COOKIE);
  if (existing) return existing;

  const response = await fetch(`${API_BASE}/auth/csrf`, {
    credentials: 'include',
  });
  if (!response.ok) {
    throw new ApiError('无法建立安全会话，请刷新页面重试', response.status);
  }
  const data = (await response.json()) as { csrf_token?: string };
  return data.csrf_token ?? readCookie(CSRF_COOKIE) ?? '';
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? 'GET').toUpperCase();
  const headers = new Headers(init?.headers);
  headers.set('Content-Type', 'application/json');
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    headers.set('X-CSRF-Token', await ensureCsrfToken());
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    method,
    credentials: 'include',
    headers,
  });
  if (!response.ok) {
    const error = (await response.json().catch(() => null)) as ErrorEnvelope | null;
    throw new ApiError(
      errorText(error, '请求失败，请稍后重试'),
      response.status,
      typeof error?.request_id === 'string' ? error.request_id : undefined,
      typeof error?.code === 'string' ? error.code : undefined,
    );
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return response.json() as Promise<T>;
}

function toSession(user: UserSummary) {
  return { user };
}

export async function login(username: string, password: string) {
  const user = await request<UserSummary>('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  });
  return toSession(user);
}

export async function register(payload: {
  username: string;
  email: string;
  displayName: string;
  password: string;
  inviteCode?: string;
}) {
  const user = await request<UserSummary>('/auth/register', {
    method: 'POST',
    body: JSON.stringify({
      username: payload.username,
      email: payload.email,
      display_name: payload.displayName,
      password: payload.password,
      invite_code: payload.inviteCode || null,
    }),
  });
  return toSession(user);
}

export async function logout(): Promise<void> {
  await request<void>('/auth/logout', { method: 'POST' });
}

export async function requestEmailVerification(): Promise<void> {
  await request<void>('/auth/email/verification/send', { method: 'POST' });
}

export async function confirmEmailVerification(token: string): Promise<void> {
  await request<void>('/auth/email/verification/confirm', {
    method: 'POST',
    body: JSON.stringify({ token }),
  });
}

export async function requestPasswordReset(email: string): Promise<void> {
  await request<void>('/auth/password/reset/request', {
    method: 'POST',
    body: JSON.stringify({ email }),
  });
}

export async function confirmPasswordReset(
  token: string,
  newPassword: string,
): Promise<void> {
  await request<void>('/auth/password/reset/confirm', {
    method: 'POST',
    body: JSON.stringify({ token, new_password: newPassword }),
  });
}

export async function getCurrentUser() {
  try {
    const user = await request<UserSummary>('/auth/me');
    return toSession(user);
  } catch (reason) {
    if (reason instanceof ApiError && reason.status === 401) {
      return null;
    }
    throw reason;
  }
}

export function getProfile(): Promise<ProfileSummary> {
  return request<ProfileSummary>('/profile');
}

export function updateProfile(payload: {
  displayName?: string;
  email?: string;
}): Promise<UserSummary> {
  const body: Record<string, string> = {};
  if (payload.displayName !== undefined) body.display_name = payload.displayName;
  if (payload.email !== undefined) body.email = payload.email;
  return request<UserSummary>('/profile', {
    method: 'PATCH',
    body: JSON.stringify(body),
  });
}

export async function changePassword(payload: {
  currentPassword: string;
  newPassword: string;
}): Promise<void> {
  await request<void>('/profile/password', {
    method: 'POST',
    body: JSON.stringify({
      current_password: payload.currentPassword,
      new_password: payload.newPassword,
    }),
  });
}

export function listDocuments(
  docType: DocType | 'all',
  signal?: AbortSignal,
): Promise<KnowledgeDocument[]> {
  const params = new URLSearchParams();
  if (docType !== 'all') {
    params.set('doc_type', docType);
  }
  const query = params.toString();
  return request<KnowledgeDocument[]>(`/documents${query ? `?${query}` : ''}`, {
    signal,
  });
}

export async function getDocumentContent(
  docId: number,
  signal?: AbortSignal,
): Promise<string> {
  const response = await fetch(`${API_BASE}/documents/${docId}/file`, {
    credentials: 'include',
    signal,
  });
  if (!response.ok) {
    throw new ApiError(
      response.status === 404 ? '文档文件不存在' : '文档内容加载失败',
      response.status,
    );
  }
  return response.text();
}

export function listChatThreads(): Promise<ChatThread[]> {
  return request<ChatThread[]>('/chat-threads');
}

export function createChatThread(title = '储能运维咨询'): Promise<ChatThread> {
  return request<ChatThread>('/chat-threads', {
    method: 'POST',
    body: JSON.stringify({ title }),
  });
}

export function getChatHistory(threadId: string): Promise<ChatHistory> {
  return request<ChatHistory>(`/chat-threads/${threadId}/messages`);
}

export function renameChatThread(threadId: string, title: string): Promise<ChatThread> {
  return request<ChatThread>(`/chat-threads/${threadId}`, {
    method: 'PATCH',
    body: JSON.stringify({ title }),
  });
}

export async function deleteChatThread(threadId: string): Promise<void> {
  await request<void>(`/chat-threads/${threadId}`, { method: 'DELETE' });
}

export async function requestSuggestion(
  threadId: string,
  signal?: AbortSignal,
): Promise<string | null> {
  try {
    const data = await request<SuggestionResponse>('/chat/suggestion', {
      method: 'POST',
      body: JSON.stringify({ thread_id: threadId }),
      signal,
    });
    return typeof data?.suggestion === 'string' && data.suggestion
      ? data.suggestion
      : null;
  } catch {
    // 建议是增强体验，失败或取消时不打断用户
    return null;
  }
}

export async function streamChat(
  threadId: string,
  message: string | undefined,
  handlers: {
    onMessage: (chunk: string) => void;
    onTrace?: (step: TraceStep) => void;
    onSources?: (sources: SourceMap) => void;
    onError?: (message: string) => void;
    onDone?: () => void;
    onInterrupt?: (payload: InterruptPayload) => void;
  },
  decision?: Record<string, unknown>,
  signal?: AbortSignal,
  continuation?: boolean,
): Promise<void> {
  const payload: Record<string, unknown> = { thread_id: threadId };
  if (message) payload.message = message;
  if (decision) payload.decision = decision;
  if (continuation) payload.continuation = true;

  const response = await fetch(`${API_BASE}/chat`, {
    method: 'POST',
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      'X-CSRF-Token': await ensureCsrfToken(),
    },
    body: JSON.stringify(payload),
    signal,
  });
  if (!response.ok || !response.body) {
    const error = (await response.json().catch(() => null)) as ErrorEnvelope | null;
    throw new ApiError(
      errorText(error, '消息发送失败，请稍后重试'),
      response.status,
      typeof error?.request_id === 'string' ? error.request_id : undefined,
      typeof error?.code === 'string' ? error.code : undefined,
    );
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let receivedAny = false;
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() ?? '';
    parts.forEach((eventText) => {
      receivedAny = handleSseEvent(eventText, handlers) || receivedAny;
    });
  }
  if (buffer.trim()) {
    receivedAny = handleSseEvent(buffer, handlers) || receivedAny;
  }
  if (!receivedAny) {
    // 后端在流开始后异常退出时只会静默关闭连接，这里兜底提示
    throw new ApiError('未收到助手回复，请稍后重试', 200);
  }
  handlers.onDone?.();
}

function handleSseEvent(
  eventText: string,
  handlers: {
    onMessage: (chunk: string) => void;
    onTrace?: (step: TraceStep) => void;
    onSources?: (sources: SourceMap) => void;
    onError?: (message: string) => void;
    onDone?: () => void;
    onInterrupt?: (payload: InterruptPayload) => void;
  },
): boolean {
  const lines = eventText.split(/\r?\n/);
  const event = lines.find((line) => line.startsWith('event:'))?.slice(6).trim();
  const data = lines
    .filter((line) => line.startsWith('data:'))
    .map((line) => line.slice(5).trimStart())
    .join('\n');
  if (!data) return false;
  if (event === 'message') {
    handlers.onMessage(parseSseMessage(data));
    return true;
  }
  if (event === 'trace') {
    const step = parseSseObject<TraceStep>(data);
    if (step) {
      handlers.onTrace?.(step);
      return true;
    }
    return false;
  }
  if (event === 'additional_info') {
    const sources = parseSseObject<SourceMap>(data);
    if (sources) {
      handlers.onSources?.(sources);
      return true;
    }
    return false;
  }
  if (event === 'interrupt') {
    const payload = parseSseObject<InterruptPayload>(data);
    if (payload && typeof payload.id === 'string' && 'value' in payload) {
      handlers.onInterrupt?.(payload);
      return true;
    }
    return false;
  }
  if (event === 'error') {
    const envelope = parseSseObject<ErrorEnvelope>(data);
    handlers.onError?.(
      typeof envelope?.message === 'string'
        ? envelope.message
        : parseSseMessage(data),
    );
    return true;
  }
  if (event === 'done') {
    handlers.onDone?.();
    return true;
  }
  return false;
}

function parseSseObject<T>(data: string): T | null {
  try {
    const value = JSON.parse(data) as unknown;
    return value && typeof value === 'object' ? (value as T) : null;
  } catch {
    return null;
  }
}

function parseSseMessage(data: string): string {
  try {
    const value = JSON.parse(data) as unknown;
    return typeof value === 'string' ? value : JSON.stringify(value);
  } catch {
    return data;
  }
}
