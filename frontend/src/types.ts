export type DocType = 'manual' | 'fault_guide' | 'inspection' | 'faq';

export interface KnowledgeDocument {
  id: number;
  name: string;
  doc_name: string;
  doc_type: DocType;
  source: string;
  image_url: string | null;
  description: string | null;
  version: string | null;
  updated_at: string | null;
  applicable_scope: string | null;
  highlights: string[];
  status: string;
}

export interface UserSummary {
  id: number;
  username: string;
  email: string;
  displayName: string | null;
  emailVerified: boolean;
}

export interface AuthSession {
  user: UserSummary;
}

export interface ProfileStats {
  threadCount: number;
  planCount: number;
}

export interface RecentThread {
  id: string;
  title: string;
  updatedAt: string;
}

export interface ProfileSummary extends UserSummary {
  role: string;
  createdAt: string;
  lastLoginAt: string | null;
  stats: ProfileStats;
  recentThreads: RecentThread[];
}

export interface ChatThread {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface TraceStep {
  id: string;
  kind: 'intent' | 'tool';
  title: string;
  status: 'running' | 'done' | 'error';
  params?: Record<string, unknown> | null;
  summary?: string | null;
  reason?: string | null;
  durationMs?: number | null;
  toolName?: string | null;
  output?: string | null;
  outputTruncated?: boolean | null;
}

export interface SourceItem {
  refId: string;
  number: number;
  doc_id: number;
  doc_name: string;
  section_path: string[];
  content: string;
}

export type SourceMap = Record<string, SourceItem>;

export interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
  trace?: TraceStep[] | null;
  additional_info?: SourceMap | null;
}

export interface PlanItemDraft {
  doc_id: number;
  doc_name: string;
  doc_type: string;
  priority: number;
  recommendation_reason?: string | null;
  action?: string | null;
  expected_effect?: string | null;
}

export interface PlanDraft {
  plan_name: string;
  scenario?: string | null;
  summary?: string | null;
  user_profile?: Record<string, unknown>;
  items: PlanItemDraft[];
}

export interface ClarifyQuestion {
  id: string;
  text: string;
  options?: string[];
  allow_text?: boolean;
}

export interface ClarifyValue {
  kind: 'clarify';
  questions: ClarifyQuestion[];
}

export interface PlanValue {
  kind: 'plan';
  plan: PlanDraft;
  confirm_info?: string;
  action?: string[];
  allow_edit?: boolean;
}

export interface GenericValue {
  kind?: string;
  [key: string]: unknown;
}

export type InterruptValue =
  | ClarifyValue
  | PlanValue
  | GenericValue;

export interface InterruptPayload {
  id: string;
  value: InterruptValue;
}

export interface ChatHistory {
  thread_id: string;
  messages: ChatMessage[];
  interrupt?: InterruptPayload[] | null;
}

export interface SuggestionResponse {
  suggestion: string | null;
}
