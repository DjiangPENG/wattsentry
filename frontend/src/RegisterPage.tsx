import {
  ArrowLeftOutlined,
  ArrowRightOutlined,
  LockOutlined,
  MailOutlined,
  SafetyOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { Alert, Form, Input } from 'antd';
import { useState } from 'react';

import { ApiError, register } from './api';
import { BrandMark } from './BrandMark';
import type { AuthSession } from './types';

interface RegisterPageProps {
  onRegistered: (session: AuthSession) => void;
  onBackToLogin: () => void;
}

interface RegisterFormValues {
  username: string;
  email: string;
  displayName: string;
  password: string;
  confirmPassword: string;
  inviteCode?: string;
}

const USERNAME_PATTERN = /^[A-Za-z0-9_\-一-鿿]+$/;

function validateUsername(_: unknown, value: string) {
  const username = (value ?? '').normalize('NFKC').trim();
  const length = Array.from(username).length;
  if (length < 2 || length > 32) {
    return Promise.reject(new Error('用户名需为 2-32 个字符'));
  }
  if (!USERNAME_PATTERN.test(username)) {
    return Promise.reject(new Error('用户名只能包含中文、字母、数字、下划线或连字符'));
  }
  return Promise.resolve();
}

export function RegisterPage({ onRegistered, onBackToLogin }: RegisterPageProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(values: RegisterFormValues) {
    setLoading(true);
    setError(null);
    try {
      const session = await register({
        username: values.username.trim(),
        email: values.email.trim(),
        displayName: values.displayName.trim(),
        password: values.password,
        inviteCode: values.inviteCode?.trim() || undefined,
      });
      onRegistered(session);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : '注册失败，请稍后重试');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-page__card">
        <div className="auth-modal__brand">
          <BrandMark size={42} />
        </div>
        <div className="auth-modal__header">
          <h2>创建账号</h2>
          <p>注册后即可使用独立的会话与方案空间</p>
        </div>
        {error ? (
          <Alert type="error" showIcon message={error} style={{ marginBottom: 16 }} />
        ) : null}
        <Form<RegisterFormValues>
          className="auth-form"
          layout="vertical"
          onFinish={submit}
          requiredMark={false}
        >
          <Form.Item
            label="用户名"
            name="username"
            rules={[
              { required: true, message: '请输入用户名' },
              { validator: validateUsername },
            ]}
          >
            <Input prefix={<UserOutlined />} size="large" autoComplete="username" />
          </Form.Item>
          <Form.Item
            label="邮箱"
            name="email"
            rules={[
              { required: true, message: '请输入邮箱' },
              { type: 'email', message: '邮箱格式不正确' },
            ]}
          >
            <Input prefix={<MailOutlined />} size="large" autoComplete="email" />
          </Form.Item>
          <Form.Item
            label="显示名"
            name="displayName"
            rules={[{ required: true, message: '请输入显示名' }]}
          >
            <Input prefix={<UserOutlined />} size="large" />
          </Form.Item>
          <Form.Item
            label="密码"
            name="password"
            rules={[
              { required: true, message: '请输入密码' },
              { min: 8, message: '密码至少 8 位' },
            ]}
          >
            <Input.Password
              prefix={<LockOutlined />}
              size="large"
              autoComplete="new-password"
            />
          </Form.Item>
          <Form.Item
            label="确认密码"
            name="confirmPassword"
            dependencies={['password']}
            rules={[
              { required: true, message: '请再次输入密码' },
              ({ getFieldValue }) => ({
                validator(_, value) {
                  if (!value || getFieldValue('password') === value) {
                    return Promise.resolve();
                  }
                  return Promise.reject(new Error('两次输入的密码不一致'));
                },
              }),
            ]}
          >
            <Input.Password
              prefix={<SafetyOutlined />}
              size="large"
              autoComplete="new-password"
            />
          </Form.Item>
          <Form.Item label="邀请码（可选）" name="inviteCode">
            <Input size="large" placeholder="若管理员启用了邀请制，请填写" />
          </Form.Item>
          <button className="auth-submit" type="submit" disabled={loading}>
            {loading ? '注册中…' : '注册并进入'} <ArrowRightOutlined />
          </button>
        </Form>
        <p className="auth-modal__note">
          <button className="auth-link" type="button" onClick={onBackToLogin}>
            <ArrowLeftOutlined /> 返回登录
          </button>
        </p>
      </div>
    </div>
  );
}
