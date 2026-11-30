import {
  ArrowLeftOutlined,
  CustomerServiceOutlined,
  HomeOutlined,
  LockOutlined,
  MessageOutlined,
  RightOutlined,
  SettingOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { Alert, Button, Form, Input, Spin, message } from 'antd';
import type { FormInstance } from 'antd';
import { useEffect, useState } from 'react';

import { ApiError, changePassword, getProfile, updateProfile } from './api';
import { BrandMark } from './BrandMark';
import type { AuthSession, ProfileSummary, UserSummary } from './types';

export type UserCenterSection = 'overview' | 'settings';

interface UserCenterPageProps {
  session: AuthSession;
  section: UserCenterSection;
  onNavigate: (path: string) => void;
  onBackHome: () => void;
  onSessionExpired: () => void;
  onSessionUpdate: (user: UserSummary) => void;
}

interface ProfileFormValues {
  displayName: string;
  email: string;
}

interface PasswordFormValues {
  currentPassword: string;
  newPassword: string;
  confirmPassword: string;
}

function formatDateTime(value: string | null): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function joinedDays(value: string): number {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 1;
  return Math.max(1, Math.ceil((Date.now() - date.getTime()) / 86_400_000));
}

export function UserCenterPage({
  session,
  section,
  onNavigate,
  onBackHome,
  onSessionExpired,
  onSessionUpdate,
}: UserCenterPageProps) {
  const [profile, setProfile] = useState<ProfileSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [savingProfile, setSavingProfile] = useState(false);
  const [savingPassword, setSavingPassword] = useState(false);
  const [profileForm] = Form.useForm<ProfileFormValues>();
  const [passwordForm] = Form.useForm<PasswordFormValues>();
  const [messageApi, contextHolder] = message.useMessage();

  const displayName = profile?.displayName || profile?.username || session.user.displayName || session.user.username;
  const initial = displayName.slice(0, 1);

  async function loadProfile() {
    setLoading(true);
    setError(null);
    try {
      const data = await getProfile();
      setProfile(data);
    } catch (reason) {
      handleError(reason);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadProfile();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function handleError(reason: unknown) {
    if (reason instanceof ApiError && reason.status === 401) {
      onSessionExpired();
      return;
    }
    setError(reason instanceof Error ? reason.message : '请求失败，请稍后重试');
  }

  async function saveProfile(values: ProfileFormValues) {
    setSavingProfile(true);
    setError(null);
    try {
      const updated = await updateProfile({
        displayName: values.displayName,
        email: values.email,
      });
      onSessionUpdate(updated);
      setProfile((current) => (current ? { ...current, ...updated } : current));
      profileForm.setFieldsValue({
        displayName: updated.displayName || updated.username,
        email: updated.email,
      });
      messageApi.success('资料已更新');
    } catch (reason) {
      handleError(reason);
    } finally {
      setSavingProfile(false);
    }
  }

  async function savePassword(values: PasswordFormValues) {
    setSavingPassword(true);
    setError(null);
    try {
      await changePassword({
        currentPassword: values.currentPassword,
        newPassword: values.newPassword,
      });
      passwordForm.resetFields();
      messageApi.success('密码已更新');
    } catch (reason) {
      handleError(reason);
    } finally {
      setSavingPassword(false);
    }
  }

  return (
    <div className="user-center-page">
      {contextHolder}
      <header className="site-header">
        <div className="site-header__inner">
          <button className="brand brand-button" type="button" onClick={onBackHome}>
            <BrandMark size={38} />
            <span className="brand__text">
              <strong>WattSentry</strong>
              <small>储能运维 · STORAGE OPS</small>
            </span>
          </button>
          <nav className="site-nav" aria-label="主导航">
            <a href="#overview" onClick={(event) => { event.preventDefault(); onNavigate('/me'); }}>
              我的主页
            </a>
            <a href="#settings" onClick={(event) => { event.preventDefault(); onNavigate('/me/settings'); }}>
              个人中心
            </a>
          </nav>
          <div className="site-actions">
            <span className="user-chip">
              <span className="user-chip__avatar">{initial}</span>
              <span className="user-chip__name">{displayName}</span>
            </span>
            <Button type="text" icon={<ArrowLeftOutlined />} onClick={onBackHome}>
              返回文档库
            </Button>
          </div>
        </div>
      </header>

      <main className="user-center">
        <aside className="user-center__rail">
          <div className="user-center__identity">
            <span className="user-center__avatar">{initial}</span>
            <div>
              <strong>{displayName}</strong>
              <small>@{profile?.username ?? session.user.username}</small>
            </div>
          </div>
          <nav className="user-center__nav" aria-label="用户中心导航">
            <button
              type="button"
              className={section === 'overview' ? 'is-active' : ''}
              onClick={() => onNavigate('/me')}
            >
              <HomeOutlined />
              我的主页
            </button>
            <button
              type="button"
              className={section === 'settings' ? 'is-active' : ''}
              onClick={() => onNavigate('/me/settings')}
            >
              <SettingOutlined />
              个人中心
            </button>
          </nav>
          <p className="user-center__hint">
            账号资料仅自己可见。修改密码后请妥善保管新密码。
          </p>
        </aside>

        <section className="user-center__content">
          {loading ? (
            <div className="user-center__loading">
              <Spin size="large" />
            </div>
          ) : error && !profile ? (
            <Alert
              type="error"
              showIcon
              message="资料加载失败"
              description={error}
              action={<Button onClick={() => void loadProfile()}>重试</Button>}
            />
          ) : profile ? (
            <>
              {error ? <Alert className="user-center__alert" type="error" showIcon message={error} /> : null}
              {section === 'overview' ? (
                <Overview
                  profile={profile}
                  displayName={displayName}
                  initial={initial}
                  onNavigate={onNavigate}
                />
              ) : (
                <Settings
                  profile={profile}
                  profileForm={profileForm}
                  passwordForm={passwordForm}
                  savingProfile={savingProfile}
                  savingPassword={savingPassword}
                  onSaveProfile={saveProfile}
                  onSavePassword={savePassword}
                />
              )}
            </>
          ) : null}
        </section>
      </main>
    </div>
  );
}

function Overview({
  profile,
  displayName,
  initial,
  onNavigate,
}: {
  profile: ProfileSummary;
  displayName: string;
  initial: string;
  onNavigate: (path: string) => void;
}) {
  return (
    <div className="user-panel">
      <div className="user-hero">
        <span className="user-hero__avatar">{initial}</span>
        <div className="user-hero__copy">
          <p className="eyebrow eyebrow--dark">
            <span className="eyebrow__dot" />
            01 / MY HOMEPAGE
          </p>
          <h1>你好，{displayName}</h1>
          <p>
            储能运维知识助手 · 已加入 {joinedDays(profile.createdAt)} 天 · 上次登录{' '}
            {formatDateTime(profile.lastLoginAt)}
          </p>
        </div>
        <Button
          type="primary"
          size="large"
          icon={<CustomerServiceOutlined />}
          onClick={() => onNavigate('/advisor')}
        >
          去问助手
        </Button>
      </div>

      <div className="user-stat-grid">
        <div className="user-stat">
          <span>会话数</span>
          <strong>{String(profile.stats.threadCount).padStart(2, '0')}</strong>
          <small>与助手的历史对话</small>
        </div>
        <div className="user-stat">
          <span>方案数</span>
          <strong>{String(profile.stats.planCount).padStart(2, '0')}</strong>
          <small>已确认的处置方案</small>
        </div>
        <div className="user-stat">
          <span>账号角色</span>
          <strong className="user-stat__text">{profile.role}</strong>
          <small>加入于 {formatDateTime(profile.createdAt)}</small>
        </div>
      </div>

      <div className="user-section">
        <div className="user-section__head">
          <div>
            <p className="eyebrow eyebrow--dark">
              <span className="eyebrow__dot" />
              02 / RECENT THREADS
            </p>
            <h2>最近会话</h2>
          </div>
          <button type="button" className="user-link" onClick={() => onNavigate('/advisor')}>
            全部会话 <RightOutlined />
          </button>
        </div>
        {profile.recentThreads.length ? (
          <ul className="user-thread-list">
            {profile.recentThreads.map((thread) => (
              <li key={thread.id}>
                <button
                  type="button"
                  onClick={() => onNavigate(`/advisor?thread=${thread.id}`)}
                >
                  <span className="user-thread-list__icon"><MessageOutlined /></span>
                  <span className="user-thread-list__text">
                    <strong>{thread.title || '未命名会话'}</strong>
                    <small>{formatDateTime(thread.updatedAt)}</small>
                  </span>
                  <RightOutlined />
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="user-empty">还没有会话，去助手提一个问题吧。</p>
        )}
      </div>

      <div className="user-quick">
        <button type="button" onClick={() => onNavigate('/')}>
          <UserOutlined />
          浏览文档库
        </button>
        <button type="button" onClick={() => onNavigate('/me/settings')}>
          <SettingOutlined />
          修改个人信息
        </button>
        <button type="button" onClick={() => onNavigate('/advisor')}>
          <MessageOutlined />
          继续咨询
        </button>
      </div>
    </div>
  );
}

function Settings({
  profile,
  profileForm,
  passwordForm,
  savingProfile,
  savingPassword,
  onSaveProfile,
  onSavePassword,
}: {
  profile: ProfileSummary;
  profileForm: FormInstance<ProfileFormValues>;
  passwordForm: FormInstance<PasswordFormValues>;
  savingProfile: boolean;
  savingPassword: boolean;
  onSaveProfile: (values: ProfileFormValues) => Promise<void>;
  onSavePassword: (values: PasswordFormValues) => Promise<void>;
}) {
  return (
    <div className="user-panel">
      <div className="user-section">
        <div className="user-section__head">
          <div>
            <p className="eyebrow eyebrow--dark">
              <span className="eyebrow__dot" />
              01 / BASIC INFO
            </p>
            <h2>基本信息</h2>
            <p className="user-section__lead">用户名是登录标识，创建后不可修改。</p>
          </div>
        </div>
        <Form
          form={profileForm}
          layout="vertical"
          requiredMark={false}
          className="user-form"
          initialValues={{
            displayName: profile.displayName || profile.username,
            email: profile.email,
          }}
          onFinish={onSaveProfile}
        >
          <Form.Item label="用户名">
            <Input value={profile.username} disabled />
          </Form.Item>
          <Form.Item
            name="displayName"
            label="显示名"
            rules={[
              { required: true, whitespace: true, message: '请输入显示名' },
              { max: 100, message: '显示名最多 100 个字符' },
            ]}
          >
            <Input maxLength={100} placeholder="在界面中展示的名字" />
          </Form.Item>
          <Form.Item
            name="email"
            label="邮箱"
            extra="请确认邮箱可以正常接收邮件，修改后不会发送验证邮件。"
            rules={[
              { required: true, message: '请输入邮箱' },
              { type: 'email', message: '邮箱格式不正确' },
            ]}
          >
            <Input maxLength={160} placeholder="name@example.com" />
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={savingProfile}>
            保存修改
          </Button>
        </Form>
      </div>

      <div className="user-section">
        <div className="user-section__head">
          <div>
            <p className="eyebrow eyebrow--dark">
              <span className="eyebrow__dot" />
              02 / SECURITY
            </p>
            <h2>修改密码</h2>
            <p className="user-section__lead">需要验证当前密码，新密码至少 8 位。</p>
          </div>
        </div>
        <Form
          form={passwordForm}
          layout="vertical"
          requiredMark={false}
          className="user-form"
          onFinish={onSavePassword}
        >
          <Form.Item
            name="currentPassword"
            label="当前密码"
            rules={[{ required: true, message: '请输入当前密码' }]}
          >
            <Input.Password autoComplete="current-password" prefix={<LockOutlined />} />
          </Form.Item>
          <Form.Item
            name="newPassword"
            label="新密码"
            rules={[
              { required: true, message: '请输入新密码' },
              { min: 8, message: '新密码至少 8 位' },
              { max: 128, message: '新密码最多 128 位' },
            ]}
          >
            <Input.Password autoComplete="new-password" prefix={<LockOutlined />} />
          </Form.Item>
          <Form.Item
            name="confirmPassword"
            label="确认新密码"
            dependencies={['newPassword']}
            rules={[
              { required: true, message: '请再次输入新密码' },
              ({ getFieldValue }) => ({
                validator(_, value) {
                  if (!value || getFieldValue('newPassword') === value) {
                    return Promise.resolve();
                  }
                  return Promise.reject(new Error('两次输入的新密码不一致'));
                },
              }),
            ]}
          >
            <Input.Password autoComplete="new-password" prefix={<LockOutlined />} />
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={savingPassword}>
            更新密码
          </Button>
        </Form>
      </div>
    </div>
  );
}
