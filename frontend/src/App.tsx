import { Spin } from 'antd';
import { useEffect, useState } from 'react';

import { AdvisorPage } from './AdvisorPage';
import { clearLegacySession } from './auth';
import { getCurrentUser, logout as apiLogout } from './api';
import { HomePage } from './HomePage';
import { RegisterPage } from './RegisterPage';
import { UserCenterPage } from './UserCenterPage';
import type { AuthSession, UserSummary } from './types';

function navigate(path: string) {
  window.history.pushState({}, '', path);
  window.dispatchEvent(new PopStateEvent('popstate'));
}

export default function App() {
  const [path, setPath] = useState(window.location.pathname);
  const [search, setSearch] = useState(window.location.search);
  const [session, setSession] = useState<AuthSession | null>(null);
  const [loading, setLoading] = useState(true);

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

  const isUserCenter = path === '/me' || path === '/me/settings';
  const userCenterSection = path === '/me/settings' ? 'settings' : 'overview';
  const initialThreadId = new URLSearchParams(search).get('thread') ?? undefined;

  useEffect(() => {
    if (session && path === '/register') {
      navigate('/advisor');
    }
  }, [session, path]);

  function authenticated(nextSession: AuthSession) {
    setSession(nextSession);
    if (isUserCenter) navigate(path);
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

  if (loading) {
    return (
      <div className="app-loading">
        <Spin size="large" />
      </div>
    );
  }

  if (path === '/register' && !session) {
    return (
      <RegisterPage
        onRegistered={(nextSession) => {
          setSession(nextSession);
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

  if (path === '/advisor' && session) {
    return (
      <AdvisorPage
        session={session}
        initialThreadId={initialThreadId}
        onBack={() => navigate('/')}
        onOpenProfile={() => navigate('/me')}
        onSessionExpired={sessionExpired}
      />
    );
  }

  return (
    <HomePage
      session={session}
      initialAuthOpen={path === '/advisor' || isUserCenter}
      initialConsultAfterLogin={path === '/advisor'}
      onAuthenticated={authenticated}
      onLogout={() => {
        void logout();
      }}
      onConsult={() => navigate('/advisor')}
      onRegister={() => navigate('/register')}
      onOpenProfile={(section) => navigate(section === 'settings' ? '/me/settings' : '/me')}
    />
  );
}
