import {
  DownOutlined,
  LoginOutlined,
  LogoutOutlined,
  SettingOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { Button, Dropdown, message } from 'antd';
import type { MenuProps } from 'antd';

import { ApiError, requestEmailVerification } from './api';
import { BrandMark } from './BrandMark';
import type { AuthSession } from './types';

export type HeaderSection = 'start' | 'documents' | 'guide';

interface SiteHeaderProps {
  active: HeaderSection;
  session: AuthSession | null;
  onNavigate: (path: string) => void;
  onOpenProfile: (section: 'overview' | 'settings') => void;
  onLogout: () => void;
  onLogin: () => void;
}

export function SiteHeader({
  active,
  session,
  onNavigate,
  onOpenProfile,
  onLogout,
  onLogin,
}: SiteHeaderProps) {
  async function resendVerification() {
    try {
      await requestEmailVerification();
      message.success('验证邮件已发送，请查收');
    } catch (reason) {
      message.warning(
        reason instanceof ApiError && reason.status === 429
          ? reason.message
          : '发送失败，请稍后重试',
      );
    }
  }

  const userMenu: MenuProps = {
    items: [
      { key: 'overview', icon: <UserOutlined />, label: '我的主页' },
      { key: 'settings', icon: <SettingOutlined />, label: '个人中心' },
      { type: 'divider' },
      { key: 'logout', icon: <LogoutOutlined />, label: '退出登录', danger: true },
    ],
    onClick: ({ key }) => {
      if (key === 'logout') {
        onLogout();
        return;
      }
      onOpenProfile(key === 'settings' ? 'settings' : 'overview');
    },
  };

  return (
    <header className="site-header">
      <div className="site-header__inner">
        <button
          className="brand brand-button"
          type="button"
          aria-label="WattSentry 首页"
          onClick={() => onNavigate('/')}
        >
          <BrandMark size={38} />
          <span className="brand__text">
            <strong>WattSentry</strong>
          </span>
        </button>

        <nav className="site-nav" aria-label="主导航">
          <a
            className={active === 'documents' ? 'is-active' : undefined}
            href="/documents"
            onClick={(event) => {
              event.preventDefault();
              onNavigate('/documents');
            }}
          >
            运维文档
          </a>
          <a
            className={active === 'guide' ? 'is-active' : undefined}
            href="/guide"
            onClick={(event) => {
              event.preventDefault();
              onNavigate('/guide');
            }}
          >
            使用说明
          </a>
        </nav>

        <div className="site-actions">
          {session ? (
            <Dropdown menu={userMenu} trigger={['click']} placement="bottomRight">
              <button type="button" className="user-chip user-chip--menu">
                <span className="user-chip__avatar">
                  {(session.user.displayName || session.user.username).slice(0, 1)}
                </span>
                <span className="user-chip__name">
                  {session.user.displayName || session.user.username}
                </span>
                <DownOutlined className="user-chip__caret" />
              </button>
            </Dropdown>
          ) : (
            <Button className="login-btn" icon={<LoginOutlined />} onClick={onLogin}>
              登录
            </Button>
          )}
        </div>
      </div>
      {session && !session.user.emailVerified ? (
        <div className="email-verify-banner" role="status">
          <span>你的注册邮箱尚未验证，验证后可找回密码。</span>
          <button className="auth-link" type="button" onClick={resendVerification}>
            重新发送验证邮件
          </button>
        </div>
      ) : null}
    </header>
  );
}
