import {
  ArrowLeftOutlined,
  BulbOutlined,
  CheckCircleFilled,
  CloseOutlined,
  DeleteOutlined,
  EditOutlined,
  FileTextOutlined,
  LoadingOutlined,
  MessageOutlined,
  MoreOutlined,
  PlusOutlined,
  RightOutlined,
  SendOutlined,
  StopFilled,
  ToolOutlined,
  UnorderedListOutlined,
} from '@ant-design/icons';
import { Button, Dropdown, Input, Modal, Radio, Spin, Tooltip } from 'antd';
import { useEffect, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';

import {
  ApiError,
  createChatThread,
  deleteChatThread,
  getChatHistory,
  listChatThreads,
  listDocuments,
  renameChatThread,
  requestSuggestion,
  streamChat,
} from './api';
import { BrandMark } from './BrandMark';
import { formatDocType } from './docTypeLabels';
import { InterruptCard } from './InterruptCard';
import { MarkdownMessage } from './MarkdownMessage';
import type { SourceReference } from './MarkdownMessage';
import { SourceDrawer } from './SourceDrawer';
import type {
  AuthSession,
  ChatMessage,
  ChatThread,
  InterruptPayload,
  KnowledgeDocument,
  SourceItem,
  SourceMap,
  TraceStep,
} from './types';

const SUGGESTIONS = [
  'PCS 频繁报过温降额，应该按什么顺序排查？',
  '电池簇压差持续偏大，巡检时要重点看哪些项？',
  '并网点功率因数考核不达标，处置流程是什么？',
];

const SUGGESTION_PREF_KEY = 'wattsentry_suggestion_enabled';
const COMPOSER_PLACEHOLDER =
  '描述你的储能运维问题，例如：PCS 报 E-021 过温降额，应该怎么排查？';
const FOLLOWUP_PLACEHOLDER = '继续提问…';

function isAbortError(reason: unknown): boolean {
  return reason instanceof Error && reason.name === 'AbortError';
}

function readSuggestionPreference(): boolean {
  try {
    return window.localStorage.getItem(SUGGESTION_PREF_KEY) !== '0';
  } catch {
    return true;
  }
}

function formatThreadTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' });
}

const TRACE_STATUS_LABELS: Record<TraceStep['status'], string> = {
  running: '进行中',
  done: '已完成',
  error: '失败',
};

const TOOL_LABELS: Record<string, string> = {
  retrieve_document_chunks: '检索知识库',
  query_candidate_documents: '查询候选文档',
  save_ops_plan: '保存处置方案',
};

const INTENT_LABELS: Record<string, string> = {
  recommendation_plan: '推荐方案',
  human_handoff: '转人工',
  chitchat: '闲聊',
  fallback: '兜底',
  ticket: '运维工单',
};

interface TraceGroup {
  key: string;
  label: string;
  kind: TraceStep['kind'];
  steps: TraceStep[];
}

function traceStepLabel(step: TraceStep): string {
  if (step.kind === 'intent') return step.title.replace(/^意图路由/, '意图识别');
  const raw = step.title.replace(/^调用工具 · /, '');
  return TOOL_LABELS[raw] ?? step.title;
}

function sanitizeReason(reason: string): string {
  let text = reason;
  for (const [intent, label] of Object.entries(INTENT_LABELS)) {
    text = text.split(intent).join(label);
  }
  return text;
}

function groupTraceSteps(steps: TraceStep[]): TraceGroup[] {
  const groups: TraceGroup[] = [];
  for (const step of steps) {
    const label = traceStepLabel(step);
    const last = groups[groups.length - 1];
    if (step.kind === 'tool' && last?.kind === 'tool' && last.label === label) {
      last.steps.push(step);
    } else {
      groups.push({
        key: `${label}-${step.id}`,
        label,
        kind: step.kind,
        steps: [step],
      });
    }
  }
  return groups;
}

function formatDuration(ms: number): string {
  return `${(ms / 1000).toFixed(1)}s`;
}

function groupDuration(steps: TraceStep[]): number {
  return steps.reduce((sum, step) => sum + (step.durationMs ?? 0), 0);
}

function groupStatus(steps: TraceStep[]): TraceStep['status'] {
  if (steps.some((step) => step.status === 'running')) return 'running';
  if (steps.some((step) => step.status === 'error')) return 'error';
  return 'done';
}

function sourceRefsOf(message: ChatMessage): SourceReference[] {
  const map = message.additional_info;
  if (!map) return [];
  return Object.entries(map).map(([sourceId, item], index) => ({
    sourceId,
    number: item?.number ?? index + 1,
  }));
}

function resolveSource(message: ChatMessage, refId: string): SourceItem | null {
  const item = message.additional_info?.[refId];
  if (!item) return null;
  return {
    ...item,
    refId: item.refId || refId,
    number: item.number || 1,
  };
}

const TODO_TOOL_NAME = 'write_todos';

type TodoStatus = 'pending' | 'in_progress' | 'completed';

interface TodoItem {
  content: string;
  status: TodoStatus;
}

interface TodoSnapshot {
  todos: TodoItem[];
  calls: number;
  status: TraceStep['status'];
}

function readTodoItems(params: TraceStep['params']): TodoItem[] | null {
  const raw = params?.todos;
  if (!Array.isArray(raw)) return null;
  const items: TodoItem[] = [];
  for (const entry of raw) {
    if (!entry || typeof entry !== 'object') continue;
    const { content, status } = entry as { content?: unknown; status?: unknown };
    if (typeof content !== 'string' || !content.trim()) continue;
    items.push({
      content,
      status:
        status === 'completed' || status === 'in_progress' ? status : 'pending',
    });
  }
  return items.length ? items : null;
}

function latestTodoSnapshot(steps: TraceStep[]): TodoSnapshot | null {
  let todos: TodoItem[] | null = null;
  let calls = 0;
  let status: TraceStep['status'] = 'done';
  for (const step of steps) {
    if (step.toolName !== TODO_TOOL_NAME) continue;
    calls += 1;
    status = step.status;
    todos = readTodoItems(step.params) ?? todos;
  }
  return todos ? { todos, calls, status } : null;
}

function TodoChecklist({ snapshot }: { snapshot: TodoSnapshot }) {
  const { todos, calls, status } = snapshot;
  const doneCount = todos.filter((item) => item.status === 'completed').length;
  return (
    <div className="trace-todo">
      <div className="trace-group__head">
        <span className="trace-group__icon"><UnorderedListOutlined /></span>
        <strong>任务清单</strong>
        {calls > 1 ? <span className="trace-group__count">×{calls}</span> : null}
        <span className="trace-todo__progress">
          {doneCount}/{todos.length}
        </span>
        {status === 'running' ? <span className="trace-todo__live">更新中</span> : null}
      </div>
      <ul className="trace-todo__list">
        {todos.map((item, index) => (
          <li
            className={`trace-todo__item trace-todo__item--${item.status}`}
            key={`${index}-${item.content}`}
          >
            <span className="trace-todo__icon">
              {item.status === 'completed' ? (
                <CheckCircleFilled />
              ) : item.status === 'in_progress' ? (
                <LoadingOutlined spin />
              ) : (
                <span className="trace-todo__dot" />
              )}
            </span>
            <span className="trace-todo__text">{item.content}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function TraceStepRow({ step }: { step: TraceStep }) {
  const [open, setOpen] = useState(false);
  const [showFull, setShowFull] = useState(false);
  const output = step.output ?? '';
  const preview = output.slice(0, 800);
  const hasParams = Boolean(step.toolName) || Boolean(step.params && Object.keys(step.params).length);
  const hasDetails = hasParams || Boolean(output);

  return (
    <li className="trace-step-row">
      <button
        className="trace-step-row__head"
        type="button"
        onClick={() => hasDetails && setOpen((value) => !value)}
        aria-expanded={open}
        disabled={!hasDetails}
      >
        <span className={`trace-step-row__mark trace-step-row__mark--${step.status}`} />
        <span className="trace-step-row__label">
          {step.summary || (step.status === 'running' ? '正在执行…' : '已完成')}
        </span>
        {step.durationMs ? (
          <span className="trace-duration">{formatDuration(step.durationMs)}</span>
        ) : null}
        {hasDetails ? <RightOutlined className="trace-step-row__chevron" /> : null}
      </button>
      {open && hasDetails ? (
        <div className="trace-step-row__body">
          {hasParams ? (
            <div className="trace-detail">
              <div className="trace-detail__title">
                调用参数
                {step.toolName ? <code>{step.toolName}</code> : null}
              </div>
              <pre>{JSON.stringify(step.params ?? {}, null, 2)}</pre>
            </div>
          ) : null}
          {output ? (
            <div className="trace-detail">
              <div className="trace-detail__title">返回内容</div>
              <pre>{showFull ? output : preview}{!showFull && output.length > preview.length ? '…' : ''}</pre>
              {output.length > preview.length ? (
                <button
                  className="trace-detail__toggle"
                  type="button"
                  onClick={() => setShowFull((value) => !value)}
                >
                  {showFull ? '收起' : '展开全部'}
                </button>
              ) : null}
              {step.outputTruncated ? (
                <p className="trace-detail__hint">
                  内容过长，仅保留前 {output.length} 个字符。
                </p>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

function TraceBlock({ steps }: { steps: TraceStep[] }) {
  const [collapsed, setCollapsed] = useState(false);
  const running = steps.some((step) => step.status === 'running');

  useEffect(() => {
    if (running) setCollapsed(false);
  }, [running]);

  if (!steps.length) return null;

  const todoSnapshot = latestTodoSnapshot(steps);
  const visibleSteps = todoSnapshot
    ? steps.filter((step) => step.toolName !== TODO_TOOL_NAME)
    : steps;
  const groups = groupTraceSteps(visibleSteps);
  const totalDuration = groupDuration(steps);

  return (
    <section className={`trace-block${collapsed ? ' is-collapsed' : ''}`}>
      <button
        className="trace-block__head"
        type="button"
        onClick={() => setCollapsed((value) => !value)}
        aria-expanded={!collapsed}
      >
        <span className="trace-block__dot" />
        <strong>思考过程</strong>
        {totalDuration > 0 ? <em>{formatDuration(totalDuration)}</em> : null}
        {running ? <span className="trace-block__live">进行中</span> : null}
        <RightOutlined className="trace-block__chevron" />
      </button>
      {collapsed ? null : (
        <div className="trace-groups">
          {todoSnapshot ? <TodoChecklist snapshot={todoSnapshot} /> : null}
          {groups.map((group) =>
            group.kind === 'intent' ? (
              <div className="trace-intent" key={group.key}>
                <div className="trace-group__head">
                  <span className="trace-group__icon"><BulbOutlined /></span>
                  <strong>{group.label}</strong>
                  {group.steps[0].durationMs ? (
                    <span className="trace-duration">
                      {formatDuration(group.steps[0].durationMs)}
                    </span>
                  ) : null}
                </div>
                {group.steps[0].reason ? (
                  <p className="trace-intent__reason">
                    {sanitizeReason(group.steps[0].reason)}
                  </p>
                ) : null}
              </div>
            ) : (
              <div className="trace-group" key={group.key}>
                <div className="trace-group__head">
                  <span className="trace-group__icon"><ToolOutlined /></span>
                  <strong>{group.label}</strong>
                  {group.steps.length > 1 ? (
                    <span className="trace-group__count">×{group.steps.length}</span>
                  ) : null}
                  {groupDuration(group.steps) > 0 ? (
                    <span className="trace-duration">
                      {formatDuration(groupDuration(group.steps))}
                    </span>
                  ) : null}
                  <span className={`trace-status trace-status--${groupStatus(group.steps)}`}>
                    {TRACE_STATUS_LABELS[groupStatus(group.steps)]}
                  </span>
                </div>
                <ul className="trace-step-list">
                  {group.steps.map((step) => (
                    <TraceStepRow key={step.id} step={step} />
                  ))}
                </ul>
              </div>
            ),
          )}
        </div>
      )}
    </section>
  );
}

interface AdvisorPageProps {
  session: AuthSession;
  initialThreadId?: string;
  initialDraft?: string;
  onDraftConsumed?: () => void;
  onBack: () => void;
  onOpenProfile: () => void;
  onSessionExpired: () => void;
}

export function AdvisorPage({
  session,
  initialThreadId,
  initialDraft,
  onDraftConsumed,
  onBack,
  onOpenProfile,
  onSessionExpired,
}: AdvisorPageProps) {
  const [threads, setThreads] = useState<ChatThread[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [loadingThreads, setLoadingThreads] = useState(true);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<ChatThread | null>(null);
  const [pendingInterrupts, setPendingInterrupts] = useState<InterruptPayload[]>([]);
  const [activeSource, setActiveSource] = useState<SourceItem | null>(null);
  const [renameTitle, setRenameTitle] = useState('');
  const [renamingSaving, setRenamingSaving] = useState(false);
  const [suggestion, setSuggestion] = useState<string | null>(null);
  const [suggestionEnabled, setSuggestionEnabled] = useState(
    readSuggestionPreference,
  );
  const [contextDocument, setContextDocument] = useState<KnowledgeDocument | null>(
    null,
  );
  const [docPickerOpen, setDocPickerOpen] = useState(false);
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [loadingDocuments, setLoadingDocuments] = useState(false);
  const [documentsError, setDocumentsError] = useState<string | null>(null);
  const [selectedDocumentId, setSelectedDocumentId] = useState<number | null>(
    null,
  );
  const [stopping, setStopping] = useState(false);
  const [stoppedTurn, setStoppedTurn] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const draftConsumedRef = useRef<string | null>(null);
  const inputRef = useRef('');
  const suggestionEnabledRef = useRef(suggestionEnabled);
  const suggestionAbortRef = useRef<AbortController | null>(null);
  const suggestionSeqRef = useRef(0);
  const streamAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    loadThreads();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const draft = initialDraft?.trim();
    if (!draft || draftConsumedRef.current === draft) return;
    draftConsumedRef.current = draft;
    void sendDraft(draft);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialDraft]);

  useEffect(() => {
    const node = scrollRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [messages]);

  useEffect(() => {
    inputRef.current = input;
  }, [input]);

  useEffect(() => {
    suggestionEnabledRef.current = suggestionEnabled;
  }, [suggestionEnabled]);

  useEffect(
    () => () => {
      suggestionSeqRef.current += 1;
      suggestionAbortRef.current?.abort();
    },
    [],
  );

  function clearSuggestion() {
    suggestionSeqRef.current += 1;
    suggestionAbortRef.current?.abort();
    suggestionAbortRef.current = null;
    setSuggestion(null);
  }

  async function requestSuggestionFor(threadId: string) {
    if (!suggestionEnabledRef.current) return;

    clearSuggestion();
    const seq = suggestionSeqRef.current;
    const controller = new AbortController();
    suggestionAbortRef.current = controller;

    try {
      const text = await requestSuggestion(threadId, controller.signal);
      if (seq !== suggestionSeqRef.current || !text) return;
      if (inputRef.current.trim()) return;
      setSuggestion(text);
    } finally {
      if (suggestionAbortRef.current === controller) {
        suggestionAbortRef.current = null;
      }
    }
  }

  function toggleSuggestion() {
    const next = !suggestionEnabled;
    setSuggestionEnabled(next);
    suggestionEnabledRef.current = next;
    try {
      window.localStorage.setItem(SUGGESTION_PREF_KEY, next ? '1' : '0');
    } catch {
      // 存储不可用时只在当前页面生效
    }
    if (!next) {
      clearSuggestion();
    } else if (activeId) {
      // 打开后立即为当前会话补一条建议，不必等下一轮对话
      void requestSuggestionFor(activeId);
    }
  }

  function acceptSuggestion(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (!suggestion || input || event.nativeEvent.isComposing) return;
    if (event.key !== 'Tab' && event.key !== 'ArrowRight') return;
    event.preventDefault();
    setInput(suggestion);
    inputRef.current = suggestion;
    setSuggestion(null);
  }

  async function openDocumentPicker() {
    setDocPickerOpen(true);
    setSelectedDocumentId(contextDocument?.id ?? null);
    setDocumentsError(null);
    setLoadingDocuments(true);
    try {
      const list = await listDocuments('all');
      setDocuments(list);
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) {
        onSessionExpired();
        return;
      }
      setDocumentsError(
        reason instanceof Error ? reason.message : '文档列表加载失败，请稍后重试',
      );
    } finally {
      setLoadingDocuments(false);
    }
  }

  function confirmDocumentPicker() {
    const picked =
      documents.find((doc) => doc.id === selectedDocumentId) ?? null;
    if (picked) setContextDocument(picked);
    setDocPickerOpen(false);
  }

  function composeOutgoing(content: string): string {
    if (!contextDocument) return content;
    return `（本条提问限定文档《${contextDocument.name}》，文档 ID ${contextDocument.id}）\n\n${content}`;
  }

  function stopGeneration() {
    if (!sending || stopping) return;
    setStopping(true);
    streamAbortRef.current?.abort();
  }

  async function continueGeneration() {
    if (!activeId || sending || !stoppedTurn) return;
    const targetId = activeId;
    clearSuggestion();
    setStoppedTurn(false);
    setSending(true);
    setStopping(false);
    setError(null);

    const last = messages[messages.length - 1];
    const appendToExisting =
      last?.role === 'assistant' && Boolean(last.content);
    if (!appendToExisting) {
      setMessages((current) => [
        ...current,
        { role: 'assistant', content: '', trace: [], additional_info: {} },
      ]);
    }

    const controller = new AbortController();
    streamAbortRef.current = controller;

    let completed = false;
    let interrupted = false;
    let failed = false;
    let stopped = false;

    try {
      await streamChat(
        targetId,
        undefined,
        {
          onMessage: appendAssistantChunk,
          onTrace: upsertTraceStep,
          onSources: mergeSources,
          onError: (message) => {
            failed = true;
            setError(message);
          },
          onDone: () => {
            if (!interrupted && !failed) completed = true;
            setSending(false);
          },
          onInterrupt: (payload) => {
            interrupted = true;
            receiveInterrupt(payload);
          },
        },
        undefined,
        controller.signal,
        true,
      );
    } catch (reason) {
      if (isAbortError(reason)) {
        stopped = true;
      } else {
        failed = true;
        handleError(reason);
      }
    } finally {
      if (streamAbortRef.current === controller) streamAbortRef.current = null;
      setSending(false);
      setStopping(false);
      setStoppedTurn(stopped);
      setMessages((current) => {
        const latest = current[current.length - 1];
        return latest?.role === 'assistant' && latest.content === ''
          ? current.slice(0, -1)
          : current;
      });
      if (completed && !interrupted && !failed) {
        void requestSuggestionFor(targetId);
      }
    }
  }

  async function loadThreads() {
    setLoadingThreads(true);
    try {
      const list = await listChatThreads();
      setThreads((current) => {
        const known = new Set(current.map((thread) => thread.id));
        return [...current, ...list.filter((thread) => !known.has(thread.id))];
      });
      if (!activeId && list.length && !initialDraft?.trim()) {
        const preferred =
          initialThreadId && list.some((item) => item.id === initialThreadId)
            ? initialThreadId
            : list[0].id;
        await openThread(preferred);
      }
    } catch (reason) {
      handleError(reason);
    } finally {
      setLoadingThreads(false);
    }
  }

  async function openThread(threadId: string) {
    clearSuggestion();
    setActiveId(threadId);
    setActiveSource(null);
    setContextDocument(null);
    setStoppedTurn(false);
    setLoadingHistory(true);
    setError(null);
    try {
      const history = await getChatHistory(threadId);
      setMessages(history.messages);
      setPendingInterrupts(history.interrupt ?? []);
    } catch (reason) {
      handleError(reason);
    } finally {
      setLoadingHistory(false);
    }
  }

  async function newThread() {
    clearSuggestion();
    try {
      const thread = await createChatThread('储能运维咨询');
      setThreads((current) => [thread, ...current]);
      setActiveId(thread.id);
      setMessages([]);
      setPendingInterrupts([]);
      setActiveSource(null);
      setContextDocument(null);
      setStoppedTurn(false);
    } catch (reason) {
      handleError(reason);
    }
  }

  function removeThread(thread: ChatThread) {
    Modal.confirm({
      title: '删除会话',
      content: `确定删除「${thread.title || '未命名会话'}」吗？删除后无法恢复。`,
      okText: '删除',
      okButtonProps: { danger: true },
      cancelText: '取消',
      onOk: async () => {
        try {
          await deleteChatThread(thread.id);
          const next = threads.filter((item) => item.id !== thread.id);
          setThreads(next);
          if (activeId === thread.id) {
            setActiveId(next[0]?.id ?? null);
            setMessages([]);
            setPendingInterrupts([]);
            setContextDocument(null);
            setStoppedTurn(false);
            if (next[0]) await openThread(next[0].id);
          }
        } catch (reason) {
          handleError(reason);
          // 抛出异常让确认框保持打开，便于用户重试
          throw reason;
        }
      },
    });
  }

  function startRename(thread: ChatThread) {
    setRenaming(thread);
    setRenameTitle(thread.title);
  }

  async function confirmRename() {
    const title = renameTitle.trim();
    if (!renaming || !title || renamingSaving) return;
    setRenamingSaving(true);
    try {
      const updated = await renameChatThread(renaming.id, title);
      setThreads((current) =>
        current.map((thread) => (thread.id === updated.id ? updated : thread)),
      );
      setRenaming(null);
    } catch (reason) {
      handleError(reason);
    } finally {
      setRenamingSaving(false);
    }
  }

  function appendAssistantChunk(chunk: string) {
    setMessages((current) => {
      const next = [...current];
      const last = next[next.length - 1];
      if (last?.role === 'assistant') {
        next[next.length - 1] = { ...last, content: last.content + chunk };
      }
      return next;
    });
  }

  function upsertTraceStep(step: TraceStep) {
    setMessages((current) => {
      const next = [...current];
      const last = next[next.length - 1];
      if (last?.role !== 'assistant') return current;
      const trace = [...(last.trace ?? [])];
      const index = trace.findIndex((item) => item.id === step.id);
      if (index >= 0) {
        trace[index] = { ...trace[index], ...step };
      } else {
        trace.push(step);
      }
      next[next.length - 1] = { ...last, trace };
      return next;
    });
  }

  function mergeSources(sources: SourceMap) {
    setMessages((current) => {
      const next = [...current];
      const last = next[next.length - 1];
      if (last?.role !== 'assistant') return current;
      const existing = last.additional_info ?? {};
      let number = Math.max(
        0,
        ...Object.values(existing).map((item) => item?.number ?? 0),
      );
      const merged: SourceMap = { ...existing };
      for (const [key, item] of Object.entries(sources)) {
        number += 1;
        merged[key] = { ...item, number };
      }
      next[next.length - 1] = { ...last, additional_info: merged };
      return next;
    });
  }

  function openSource(message: ChatMessage, refId: string) {
    const source = resolveSource(message, refId);
    if (source) setActiveSource(source);
  }

  function mergeInterrupts(
    current: InterruptPayload[],
    incoming: InterruptPayload[],
  ): InterruptPayload[] {
    const byId = new Map(current.map((item) => [item.id, item]));
    for (const item of incoming) byId.set(item.id, item);
    return [...byId.values()];
  }

  function receiveInterrupt(payload: InterruptPayload) {
    clearSuggestion();
    setSending(false);
    setStoppedTurn(false);
    setPendingInterrupts((current) => mergeInterrupts(current, [payload]));
  }

  async function respondToInterrupt(interrupt: InterruptPayload, value: unknown) {
    if (!activeId || sending) return;
    clearSuggestion();
    setPendingInterrupts((current) =>
      current.filter((item) => item.id !== interrupt.id),
    );
    setSending(true);
    setStopping(false);
    setStoppedTurn(false);
    setError(null);
    setMessages((current) => [
      ...current,
      { role: 'assistant', content: '', trace: [], additional_info: {} },
    ]);

    const controller = new AbortController();
    streamAbortRef.current = controller;

    let completed = false;
    let interrupted = false;
    let failed = false;

    try {
      await streamChat(
        activeId,
        undefined,
        {
          onMessage: appendAssistantChunk,
          onTrace: upsertTraceStep,
          onSources: mergeSources,
          onError: (message) => {
            failed = true;
            setError(message);
          },
          onDone: () => {
            if (!interrupted && !failed) completed = true;
            setSending(false);
          },
          onInterrupt: (payload) => {
            interrupted = true;
            receiveInterrupt(payload);
          },
        },
        { [interrupt.id]: value },
        controller.signal,
      );
    } catch (reason) {
      if (isAbortError(reason)) {
        // 用户主动停止：保留已生成的回答，不提示错误
        setPendingInterrupts((current) => mergeInterrupts(current, [interrupt]));
      } else {
        failed = true;
        if (reason instanceof ApiError && reason.code === 'INTERRUPT_CONSUMED') {
          // 该确认已被处理，不再把卡片放回待确认列表
          handleError(reason);
        } else {
          setPendingInterrupts((current) =>
            mergeInterrupts(current, [interrupt]),
          );
          handleError(reason);
        }
      }
    } finally {
      if (streamAbortRef.current === controller) streamAbortRef.current = null;
      setSending(false);
      setStopping(false);
      setMessages((current) => {
        const last = current[current.length - 1];
        return last?.role === 'assistant' && last.content === ''
          ? current.slice(0, -1)
          : current;
      });
      if (completed && !interrupted && !failed) {
        void requestSuggestionFor(activeId);
      }
    }
  }

  async function sendMessage(
    content: string,
    threadId: string,
    original = content,
  ) {
    clearSuggestion();
    setSending(true);
    setStopping(false);
    setStoppedTurn(false);
    setError(null);
    setMessages((current) => [
      ...current,
      { role: 'user', content },
      { role: 'assistant', content: '', trace: [], additional_info: {} },
    ]);
    setThreads((current) =>
      current.map((thread) =>
        thread.id === threadId && thread.title === '储能运维咨询'
          ? { ...thread, title: original.slice(0, 20) }
          : thread,
      ),
    );

    const controller = new AbortController();
    streamAbortRef.current = controller;

    let completed = false;
    let interrupted = false;
    let failed = false;
    let stopped = false;

    try {
      await streamChat(
        threadId,
        content,
        {
          onMessage: appendAssistantChunk,
          onTrace: upsertTraceStep,
          onSources: mergeSources,
          onError: (message) => {
            failed = true;
            setError(message);
          },
          onDone: () => {
            if (!interrupted && !failed) completed = true;
            setSending(false);
          },
          onInterrupt: (payload) => {
            interrupted = true;
            receiveInterrupt(payload);
          },
        },
        undefined,
        controller.signal,
      );
    } catch (reason) {
      if (isAbortError(reason)) {
        // 用户主动停止：保留已生成的回答，不提示错误，并允许继续生成
        stopped = true;
      } else {
        failed = true;
        if (reason instanceof ApiError && reason.code === 'CHAT_BUSY') {
          // 发送时已清空输入框，会话忙时把内容放回去，避免用户重输
          setInput(original);
          inputRef.current = original;
        }
        handleError(reason);
      }
    } finally {
      if (streamAbortRef.current === controller) streamAbortRef.current = null;
      setSending(false);
      setStopping(false);
      setStoppedTurn(stopped);
      // 流结束/失败时清掉没有内容的助手气泡
      setMessages((current) => {
        const last = current[current.length - 1];
        return last?.role === 'assistant' && last.content === ''
          ? current.slice(0, -1)
          : current;
      });
      if (completed && !interrupted && !failed) {
        void requestSuggestionFor(threadId);
      }
    }
  }

  async function send() {
    const content = input.trim();
    if (!content || sending) return;
    if (!activeId) {
      setError('请先新建一个会话。');
      return;
    }

    const outgoing = composeOutgoing(content);
    setInput('');
    inputRef.current = '';
    setContextDocument(null);
    clearSuggestion();
    await sendMessage(outgoing, activeId, content);
  }

  async function sendDraft(draft: string) {
    if (sending) return;

    let threadId = activeId;
    if (!threadId) {
      try {
        const thread = await createChatThread('储能运维咨询');
        setThreads((current) => [thread, ...current]);
        setActiveId(thread.id);
        setMessages([]);
        setPendingInterrupts([]);
        setActiveSource(null);
        setContextDocument(null);
        setStoppedTurn(false);
        threadId = thread.id;
      } catch (reason) {
        handleError(reason);
        setInput(draft);
        return;
      }
    }

    onDraftConsumed?.();
    await sendMessage(draft, threadId);
  }

  function handleError(reason: unknown) {
    clearSuggestion();
    if (reason instanceof ApiError && reason.status === 401) {
      onSessionExpired();
      return;
    }
    if (reason instanceof ApiError && reason.code === 'CHAT_BUSY') {
      setError('该会话正在生成回复，请稍后再试');
      return;
    }
    if (reason instanceof ApiError && reason.code === 'INTERRUPT_CONSUMED') {
      setError('该确认已处理，请刷新会话');
      return;
    }
    setError(reason instanceof Error ? reason.message : '请求失败，请稍后重试');
  }

  const displayName = session.user.displayName || session.user.username;
  const initial = displayName.slice(0, 1);

  return (
    <div className={`advisor-page${activeSource ? ' advisor-page--with-source' : ''}`}>
      <aside className="advisor-rail">
        <div className="advisor-rail__head">
          <BrandMark size={36} />
          <div className="advisor-rail__title">
            <strong>WattSentry</strong>
          </div>
        </div>

        <Button
          className="new-thread-btn"
          block
          icon={<PlusOutlined />}
          onClick={newThread}
        >
          新建会话
        </Button>

        <div className="advisor-rail__section">
          <span>会话记录</span>
        </div>

        <div className="thread-list">
          {loadingThreads ? (
            <div className="chat-loading"><Spin size="small" /> 正在加载会话</div>
          ) : threads.length ? (
            threads.map((thread) => (
              <div
                className={`thread-item${thread.id === activeId ? ' is-active' : ''}`}
                key={thread.id}
              >
                <button
                  className="thread-main"
                  type="button"
                  onClick={() => openThread(thread.id)}
                >
                  <span className="thread-icon"><MessageOutlined /></span>
                  <span className="thread-text">
                    <strong>{thread.title || '未命名会话'}</strong>
                    <small>{formatThreadTime(thread.updated_at)}</small>
                  </span>
                </button>
                <div className="thread-actions">
                  <Dropdown
                    trigger={['click']}
                    menu={{
                      items: [
                        { key: 'rename', icon: <EditOutlined />, label: '重命名' },
                        { key: 'delete', icon: <DeleteOutlined />, label: '删除', danger: true },
                      ],
                      onClick: ({ key }) => {
                        if (key === 'rename') startRename(thread);
                        if (key === 'delete') removeThread(thread);
                      },
                    }}
                  >
                    <Button
                      type="text"
                      size="small"
                      icon={<MoreOutlined />}
                      aria-label="会话操作"
                    />
                  </Dropdown>
                </div>
              </div>
            ))
          ) : (
            <p className="chat-empty chat-empty--rail">还没有会话，点击上方新建。</p>
          )}
        </div>

        <div className="advisor-rail__foot">
          <Button type="text" icon={<ArrowLeftOutlined />} onClick={onBack}>
            返回文档库
          </Button>
        </div>
      </aside>

      <section className="chat-panel">
        <header className="chat-topbar">
          <div className="chat-topbar__status">
            <span className="status-dot status-dot--teal" />
            <strong>储能运维知识问答</strong>
            <span className="chat-topbar__hint">父子块检索 · 引用可核验</span>
          </div>
          <button
            type="button"
            className="chat-topbar__user chat-topbar__user--link"
            onClick={onOpenProfile}
            title="进入我的主页"
          >
            <span className="chat-topbar__avatar">{initial}</span>
            <span>{displayName}</span>
          </button>
        </header>

        {error ? <div className="chat-alert" role="alert">{error}</div> : null}

        <div className="chat-scroll" ref={scrollRef}>
          <div className="chat-stream">
            {loadingHistory ? (
              <div className="chat-loading"><Spin size="small" /> 正在加载会话</div>
            ) : messages.length ? (
              messages.map((message, index) => (
                <div
                  className={`chat-message chat-message--${message.role}`}
                  key={`${message.role}-${index}`}
                >
                  <div className="chat-message__avatar">
                    {message.role === 'assistant' ? (
                      <BrandMark size={28} />
                    ) : (
                      <span>{initial}</span>
                    )}
                  </div>
                  <div className="chat-message__content">
                    {message.role === 'assistant' && message.trace?.length ? (
                      <TraceBlock steps={message.trace} />
                    ) : null}
                    <div
                      className={`chat-message__bubble${
                        message.role === 'assistant' && !message.content ? ' is-pending' : ''
                      }`}
                    >
                      {message.role === 'assistant' ? (
                        <MarkdownMessage
                          content={message.content || '正在生成…'}
                          sourceRefs={sourceRefsOf(message)}
                          onSourceClick={(refId) => openSource(message, refId)}
                        />
                      ) : (
                        message.content
                      )}
                    </div>
                  </div>
                </div>
              ))
            ) : (
              <div className="chat-empty">
                <div className="chat-empty__orb">
                  <BrandMark size={54} />
                </div>
                <h2>你好，我是 WattSentry 储能运维助手</h2>
                <p>可以问我 PCS、电池簇、并网、消防或文档里的具体章节。回答会标注出处。</p>
                <div className="chat-suggestions">
                  {SUGGESTIONS.map((question) => (
                    <button key={question} type="button" onClick={() => setInput(question)}>
                      <span>{question}</span>
                      <RightOutlined />
                    </button>
                  ))}
                </div>
              </div>
            )}
            {stoppedTurn && !sending && messages.length > 0 ? (
              <div className="chat-continue">
                <button
                  type="button"
                  className="continue-btn"
                  onClick={() => void continueGeneration()}
                  aria-label="继续生成"
                >
                  <RightOutlined />
                  继续生成
                </button>
              </div>
            ) : null}
          </div>
        </div>

        <div className="composer-dock">
          <div className="chat-composer">
            {contextDocument ? (
              <div className="composer-chips">
                <span className="composer-chip">
                  <FileTextOutlined />
                  <span className="composer-chip__name" title={contextDocument.name}>
                    {contextDocument.name}
                  </span>
                  <button
                    type="button"
                    className="composer-chip__remove"
                    onClick={() => setContextDocument(null)}
                    aria-label={`移除文档 ${contextDocument.name}`}
                  >
                    <CloseOutlined />
                  </button>
                </span>
              </div>
            ) : null}
            <div className="composer-row">
              <Dropdown
                trigger={['click']}
                placement="topLeft"
                menu={{
                  items: [
                    {
                      key: 'document',
                      icon: <FileTextOutlined />,
                      label: '从文档库添加',
                    },
                  ],
                  onClick: ({ key }) => {
                    if (key === 'document') void openDocumentPicker();
                  },
                }}
              >
                <button
                  type="button"
                  className="composer-icon-btn composer-add-btn"
                  aria-label="添加上下文"
                  aria-haspopup="menu"
                >
                  <PlusOutlined />
                </button>
              </Dropdown>
              <div className="composer-field">
                <Input.TextArea
                  value={input}
                  onChange={(event) => {
                    const value = event.target.value;
                    setInput(value);
                    inputRef.current = value;
                    if (value) clearSuggestion();
                  }}
                  placeholder={
                    suggestion && !input
                      ? ''
                      : messages.length > 0 || loadingHistory
                        ? FOLLOWUP_PLACEHOLDER
                        : COMPOSER_PLACEHOLDER
                  }
                  autoSize={{ minRows: 1, maxRows: 4 }}
                  onKeyDown={acceptSuggestion}
                  onPressEnter={(event) => {
                    if (!event.shiftKey) {
                      event.preventDefault();
                      send();
                    }
                  }}
                />
                {suggestion && !input ? (
                  <span className="composer-suggestion" aria-hidden="true">
                    {suggestion}
                  </span>
                ) : null}
              </div>
              <Tooltip
                title={
                  suggestionEnabled
                    ? '追问建议已开启，点击关闭'
                    : '追问建议已关闭，点击开启'
                }
              >
                <button
                  type="button"
                  className="composer-icon-btn"
                  data-on={suggestionEnabled || undefined}
                  onClick={toggleSuggestion}
                  aria-pressed={suggestionEnabled}
                  aria-label="追问建议"
                >
                  <BulbOutlined />
                </button>
              </Tooltip>
              {sending ? (
                <Button
                  className="send-btn send-btn--stop"
                  type="primary"
                  shape="circle"
                  icon={<StopFilled />}
                  onClick={stopGeneration}
                  disabled={stopping}
                  aria-label="停止生成"
                />
              ) : (
                <Button
                  className="send-btn"
                  type="primary"
                  shape="circle"
                  icon={<SendOutlined />}
                  onClick={send}
                  disabled={!input.trim() || !activeId}
                  aria-label="发送"
                />
              )}
            </div>
          </div>
          <p className="composer-hint">
            {suggestion && !input ? (
              <span className="composer-hint__accept">Tab 采纳建议 · </span>
            ) : null}
            <span className="composer-hint__shortcut">
              Enter 发送 · Shift + Enter 换行
            </span>
          </p>
        </div>
      </section>

      <Modal
        open={pendingInterrupts.length > 0}
        title="待确认事项"
        footer={null}
        closable={false}
        maskClosable={false}
        width={760}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {pendingInterrupts.map((item) => (
            <InterruptCard
              key={item.id}
              interrupt={item}
              submitting={sending}
              onRespond={(value) => respondToInterrupt(item, value)}
            />
          ))}
        </div>
      </Modal>

      <Modal
        open={renaming !== null}
        title="重命名会话"
        okText="保存"
        cancelText="取消"
        confirmLoading={renamingSaving}
        okButtonProps={{ disabled: !renameTitle.trim() }}
        onOk={confirmRename}
        onCancel={() => {
          if (!renamingSaving) setRenaming(null);
        }}
      >
        <Input
          value={renameTitle}
          onChange={(event) => setRenameTitle(event.target.value)}
          onPressEnter={confirmRename}
          maxLength={200}
          placeholder="请输入会话标题"
          autoFocus
        />
      </Modal>

      <Modal
        open={docPickerOpen}
        title="选择文档"
        okText="添加"
        cancelText="取消"
        okButtonProps={{
          disabled:
            selectedDocumentId == null ||
            loadingDocuments ||
            Boolean(documentsError),
        }}
        onOk={confirmDocumentPicker}
        onCancel={() => setDocPickerOpen(false)}
        width={560}
      >
        {loadingDocuments ? (
          <div className="chat-loading">
            <Spin size="small" /> 正在加载文档
          </div>
        ) : documentsError ? (
          <div className="doc-picker__error" role="alert">
            {documentsError}
          </div>
        ) : documents.length === 0 ? (
          <p className="doc-picker__empty">文档库暂无可选文档。</p>
        ) : (
          <Radio.Group
            className="doc-picker__list"
            value={selectedDocumentId}
            onChange={(event) => setSelectedDocumentId(event.target.value)}
          >
            {documents.map((document) => (
              <Radio key={document.id} value={document.id} className="doc-picker__item">
                <span className="doc-picker__name">{document.name}</span>
                <span className="doc-picker__type">
                  {formatDocType(document.doc_type)}
                </span>
              </Radio>
            ))}
          </Radio.Group>
        )}
      </Modal>

      <SourceDrawer
        source={activeSource}
        threadId={activeId ?? undefined}
        onClose={() => setActiveSource(null)}
      />
    </div>
  );
}
