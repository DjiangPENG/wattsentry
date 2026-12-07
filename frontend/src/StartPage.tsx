import { ArrowUpOutlined, MessageOutlined, RightOutlined } from '@ant-design/icons';
import { useEffect, useState } from 'react';
import type { FormEvent, KeyboardEvent } from 'react';

import { AuthModal } from './AuthModal';
import { BrandMark } from './BrandMark';
import { SiteHeader } from './SiteHeader';
import { listChatThreads } from './api';
import { clearConsultDraft, writeConsultDraft } from './consultDraft';
import type { AuthSession, ChatThread } from './types';

const SUGGESTIONS = [
  'PCS 频繁报过温降额，应该按什么顺序排查？',
  '电池簇压差持续偏大，巡检时要重点看哪些项？',
  '并网点功率因数考核不达标，处置流程是什么？',
];

function formatThreadTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  const minutes = Math.floor((Date.now() - date.getTime()) / 60_000);
  if (minutes < 1) return '刚刚';
  if (minutes < 60) return `${minutes} 分钟前`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} 小时前`;
  const days = Math.floor(hours / 24);
  if (days === 1) return '昨天';
  if (days < 7) return `${days} 天前`;
  return date.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' });
}

interface StartPageProps {
  session: AuthSession | null;
  initialAuthOpen?: boolean;
  initialConsultAfterLogin?: boolean;
  onAuthenticated: (session: AuthSession) => void;
  onConsult: (question?: string) => void;
  onOpenThread: (threadId: string) => void;
  onRegister: () => void;
  onOpenProfile: (section: 'overview' | 'settings') => void;
  onLogout: () => void;
  onNavigate: (path: string) => void;
}

export function StartPage({
  session,
  initialAuthOpen = false,
  initialConsultAfterLogin = false,
  onAuthenticated,
  onConsult,
  onOpenThread,
  onRegister,
  onOpenProfile,
  onLogout,
  onNavigate,
}: StartPageProps) {
  const [question, setQuestion] = useState('');
  const [authOpen, setAuthOpen] = useState(initialAuthOpen);
  const [consultAfterLogin, setConsultAfterLogin] = useState(
    initialAuthOpen && initialConsultAfterLogin,
  );
  const [recentThreads, setRecentThreads] = useState<ChatThread[]>([]);

  useEffect(() => {
    if (!initialAuthOpen) return;
    setConsultAfterLogin(initialConsultAfterLogin);
    setAuthOpen(true);
  }, [initialAuthOpen, initialConsultAfterLogin]);

  useEffect(() => {
    if (!session) {
      setRecentThreads([]);
      return;
    }
    let cancelled = false;
    listChatThreads()
      .then((list) => {
        if (cancelled) return;
        const sorted = [...list].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
        setRecentThreads(sorted.slice(0, 3));
      })
      .catch(() => {
        if (!cancelled) setRecentThreads([]);
      });
    return () => {
      cancelled = true;
    };
  }, [session]);

  function openAuth(continueToConsult: boolean) {
    setConsultAfterLogin(continueToConsult);
    setAuthOpen(true);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = question.trim();
    if (!text) return;
    if (session) {
      onConsult(text);
      return;
    }
    writeConsultDraft(text);
    openAuth(true);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== 'Enter' || event.shiftKey) return;
    event.preventDefault();
    event.currentTarget.form?.requestSubmit();
  }

  function authenticated(nextSession: AuthSession) {
    setAuthOpen(false);
    onAuthenticated(nextSession);
    if (consultAfterLogin) {
      setConsultAfterLogin(false);
      onConsult(question.trim() || undefined);
    }
  }

  return (
    <div className="public-page start-page">
      <SiteHeader
        active="start"
        session={session}
        onNavigate={onNavigate}
        onOpenProfile={onOpenProfile}
        onLogout={onLogout}
        onLogin={() => openAuth(false)}
      />

      <main className="start-main">
        <section className="start-panel">
          <BrandMark size={62} className="start-mark" />
          <h1>
            让每一次运维，
            <br />
            都有<em>据</em>可查。
          </h1>
          <p className="start-lead">
            设备手册、故障处理、巡检规程与常见问题，集中管理。
            <br />
            回答带引用，处置建议可追溯。
          </p>

          <form className="start-composer" onSubmit={submit}>
            <textarea
              aria-label="问题输入框"
              rows={1}
              placeholder="描述你的问题，或粘贴故障现象…"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={handleKeyDown}
            />
            <button
              className="start-send"
              type="submit"
              aria-label="发送问题"
              disabled={!question.trim()}
            >
              <ArrowUpOutlined />
            </button>
          </form>

          <div className="start-suggestions">
            {SUGGESTIONS.map((item) => (
              <button
                className="start-suggestion"
                type="button"
                key={item}
                onClick={() => setQuestion(item)}
              >
                <span>{item}</span>
                <RightOutlined />
              </button>
            ))}
          </div>

          {session && recentThreads.length ? (
            <section className="start-recent" aria-label="最近会话">
              <div className="start-recent__head">
                <h2>最近会话</h2>
                <button type="button" onClick={() => onConsult()}>
                  查看全部
                </button>
              </div>
              <ul>
                {recentThreads.map((thread) => (
                  <li key={thread.id}>
                    <button type="button" onClick={() => onOpenThread(thread.id)}>
                      <span className="start-recent__icon">
                        <MessageOutlined />
                      </span>
                      <span className="start-recent__title">
                        {thread.title || '未命名会话'}
                      </span>
                      <span className="start-recent__time">
                        {formatThreadTime(thread.updated_at)}
                      </span>
                      <RightOutlined className="start-recent__arrow" />
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
        </section>
      </main>

      <AuthModal
        open={authOpen}
        onCancel={() => {
          setAuthOpen(false);
          setConsultAfterLogin(false);
          clearConsultDraft();
        }}
        onSuccess={authenticated}
        onRegister={onRegister}
        onForgotPassword={() => {
          setAuthOpen(false);
          onNavigate('/forgot-password');
        }}
      />
    </div>
  );
}
