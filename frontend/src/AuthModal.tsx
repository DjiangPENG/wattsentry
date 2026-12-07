import { ArrowRightOutlined, LockOutlined, UserOutlined } from '@ant-design/icons';
import { Alert, Form, Input, Modal } from 'antd';
import { useState } from 'react';

import { login, ApiError } from './api';
import { BrandMark } from './BrandMark';
import type { AuthSession } from './types';

interface AuthModalProps {
  open: boolean;
  onCancel: () => void;
  onSuccess: (session: AuthSession) => void;
  onRegister: () => void;
  onForgotPassword: () => void;
}

interface AuthFormValues {
  username: string;
  password: string;
}

export function AuthModal({
  open,
  onCancel,
  onSuccess,
  onRegister,
  onForgotPassword,
}: AuthModalProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(values: AuthFormValues) {
    setLoading(true);
    setError(null);
    try {
      const session = await login(values.username.trim(), values.password);
      onSuccess(session);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : '登录失败，请稍后重试');
    } finally {
      setLoading(false);
    }
  }

  function goRegister() {
    onRegister();
  }

  return (
    <Modal
      open={open}
      title={null}
      footer={null}
      width={440}
      onCancel={onCancel}
      destroyOnHidden
      centered
      className="auth-modal"
    >
      <div className="auth-modal__brand">
        <BrandMark size={42} />
      </div>
      <div className="auth-modal__header">
        <h2>欢迎回来</h2>
        <p>登录后可使用储能运维知识问答服务</p>
      </div>
      {error ? (
        <Alert
          className="auth-error"
          type="error"
          showIcon
          message={error}
          style={{ marginBottom: 16 }}
        />
      ) : null}
      <Form<AuthFormValues>
        className="auth-form"
        layout="vertical"
        onFinish={submit}
        requiredMark={false}
      >
        <Form.Item
          label="用户名"
          name="username"
          rules={[{ required: true, message: '请输入用户名' }]}
        >
          <Input prefix={<UserOutlined />} size="large" autoComplete="username" />
        </Form.Item>
        <Form.Item
          label="密码"
          name="password"
          rules={[{ required: true, message: '请输入密码' }]}
        >
          <Input.Password
            prefix={<LockOutlined />}
            size="large"
            autoComplete="current-password"
          />
        </Form.Item>
        <div className="auth-form__aside">
          <button className="auth-link" type="button" onClick={onForgotPassword}>
            忘记密码？
          </button>
        </div>
        <button className="auth-submit" type="submit" disabled={loading}>
          {loading ? '登录中…' : '登录'} <ArrowRightOutlined />
        </button>
      </Form>
      <p className="auth-modal__note">
        还没有账号？
        <button className="auth-link" type="button" onClick={goRegister}>
          注册
        </button>
      </p>
    </Modal>
  );
}
