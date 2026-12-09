import { Spin } from 'antd';
import { useEffect, useState } from 'react';

import { AdvisorPage } from './AdvisorPage';
import { DocumentLibraryPage } from './DocumentLibraryPage';
import { DocumentReaderPage } from './DocumentReaderPage';
import { ForgotPasswordPage } from './ForgotPasswordPage';
import { GuidePage } from './GuidePage';
import { RegisterPage } from './RegisterPage';
import { ResetPasswordPage } from './ResetPasswordPage';
import { StartPage } from './StartPage';
import { UserCenterPage } from './UserCenterPage';
import { VerifyEmailPage } from './VerifyEmailPage';
import { clearLegacySession } from './auth';
import { getCurrentUser, logout as apiLogout } from './api';
import { clearConsultDraft, readConsultDraft, writeConsultDraft } from './consultDraft';
import type { AuthSession, UserSummary } from './types';

function resolveLocation(target: string) {
  const url = new URL(target, window.location.origin);
  return { path: url.pathname, search: url.search };
}

export default function App() {
  const [path, setPath] = useState(window.location.pathname);
  const [search, setSearch] = useState(window.location.search);
  const [session, setSession] = useState<AuthSession | null>(null);
  const [loading, setLoading] = useState(true);
  const [pendingDraft, setPendingDraft] = useState(() => readConsultDraft());

  function navigate(target: string) {
    const next = resolveLocation(target);
    window.history.pushState({}, '', target);
    setPath(next.path);
    setSearch(next.search);
    window.dispatchEvent(new PopStateEvent('popstate'));
  }

  useEffect(() => {
    clearLegacySession();
    getCurrentUser()
      .then(setSession)
      .catch(() => setSession(null))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    const updateLocation = () => {
      setPath(window.location.pathname);
      setSearch(window.location.search);
    };
    window.addEventListener('popstate', updateLocation);
    return () => window.removeEventListener('popstate', updateLocation);
  }, []);

  useEffect(() => {
    if (window.location.pathname !== '/') return;
    const target =
      window.location.hash === '#documents'
        ? '/documents'
        : window.location.hash === '#service'
          ? '/guide'
          : '';
    if (!target) return;
    window.history.replaceState({}, '', target);
    setPath(target);
    setSearch('');
  }, []);

  const isUserCenter = path === '/me' || path === '/me/settings';
  const userCenterSection = path === '/me/settings' ? 'settings' : 'overview';
  const readerMatch = /^\/documents\/(\d+)$/.exec(path);
  const searchParams = new URLSearchParams(search);
  const initialThreadId = searchParams.get('thread') ?? undefined;
  const loginRequested = searchParams.get('login') === '1';

  useEffect(() => {
    if (session && path === '/register') {
      navigate('/advisor');
    }
  }, [session, path]);

  function authenticated(nextSession: AuthSession) {
    setSession(nextSession);
    if (isUserCenter) {
      navigate(path);
    } else if (path === '/' && loginRequested) {
      navigate('/');
    }
  }

  function updateSessionUser(user: UserSummary) {
    setSession((current) => (current ? { ...current, user } : current));
  }

  async function logout() {
    try {
      await apiLogout();
    } catch {
      // 会话已失效时也要清空本地状态
    } finally {
      setSession(null);
      if (path === '/advisor' || isUserCenter) navigate('/');
    }
  }

  function sessionExpired() {
    setSession(null);
    navigate('/');
  }

  function consult(question?: string) {
    const text = question?.trim() ?? '';
    if (text) {
      writeConsultDraft(text);
      setPendingDraft(text);
    }
    navigate('/advisor');
  }

  function draftConsumed() {
    clearConsultDraft();
    setPendingDraft('');
  }

  if (loading) {
    return (
      <div className="app-loading">
        <Spin size="large" />
      </div>
    );
  }

  if (path === '/forgot-password') {
    return <ForgotPasswordPage onBackToLogin={() => navigate('/?login=1')} />;
  }

  if (path === '/reset-password') {
    return <ResetPasswordPage onBackToLogin={() => navigate('/?login=1')} />;
  }

  if (path === '/verify-email') {
    return <VerifyEmailPage />;
  }

  if (path === '/register' && !session) {
    return (
      <RegisterPage
        onRegistered={(nextSession) => {
          setSession(nextSession);
          const draft = readConsultDraft();
          if (draft) setPendingDraft(draft);
          navigate('/advisor');
        }}
        onBackToLogin={() => navigate('/')}
      />
    );
  }

  if (isUserCenter && session) {
    return (
      <UserCenterPage
        session={session}
        section={userCenterSection}
        onNavigate={navigate}
        onBackHome={() => navigate('/')}
        onSessionExpired={sessionExpired}
        onSessionUpdate={updateSessionUser}
      />
    );
  }

  if (readerMatch) {
    return (
      <DocumentReaderPage
        docId={Number(readerMatch[1])}
        initialSection={searchParams.get('section') ?? undefined}
        onLogin={() => navigate('/?login=1')}
        onLogout={() => {
          void logout();
        }}
        onNavigate={navigate}
        onOpenProfile={(section) => navigate(section === 'settings' ? '/me/settings' : '/me')}
        refId={searchParams.get('ref') ?? undefined}
        session={session}
        threadId={searchParams.get('thread') ?? undefined}
      />
    );
  }

  if (path === '/documents') {
    return (
      <DocumentLibraryPage
        session={session}
        onNavigate={navigate}
        onOpenProfile={(section) => navigate(section === 'settings' ? '/me/settings' : '/me')}
        onLogout={() => {
          void logout();
        }}
        onLogin={() => navigate('/?login=1')}
        onConsult={() => consult()}
      />
    );
  }

  if (path === '/guide') {
    return (
      <GuidePage
        session={session}
        onNavigate={navigate}
        onOpenProfile={(section) => navigate(section === 'settings' ? '/me/settings' : '/me')}
        onLogout={() => {
          void logout();
        }}
        onLogin={() => navigate('/?login=1')}
      />
    );
  }

  if (path === '/advisor' && session) {
    return (
      <AdvisorPage
        session={session}
        initialThreadId={initialThreadId}
        initialDraft={pendingDraft || undefined}
        onDraftConsumed={draftConsumed}
        onBack={() => navigate('/documents')}
        onOpenProfile={() => navigate('/me')}
        onSessionExpired={sessionExpired}
      />
    );
  }

  return (
    <StartPage
      session={session}
      initialAuthOpen={path === '/advisor' || isUserCenter || loginRequested}
      initialConsultAfterLogin={path === '/advisor'}
      onAuthenticated={authenticated}
      onConsult={consult}
      onOpenThread={(threadId) => navigate(`/advisor?thread=${threadId}`)}
      onRegister={() => navigate('/register')}
      onOpenProfile={(section) => navigate(section === 'settings' ? '/me/settings' : '/me')}
      onLogout={() => {
        void logout();
      }}
      onNavigate={navigate}
    />
  );
}
