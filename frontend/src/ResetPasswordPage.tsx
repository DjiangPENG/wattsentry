import { ArrowRightOutlined, LockOutlined, SafetyOutlined } from '@ant-design/icons';
import { Alert, Form, Input } from 'antd';
import { useState } from 'react';

import { ApiError, confirmPasswordReset } from './api';
import { BrandMark } from './BrandMark';
import { readAndClearHashToken } from './hashToken';

interface ResetPasswordPageProps {
  onBackToLogin: () => void;
}

export function ResetPasswordPage({ onBackToLogin }: ResetPasswordPageProps) {
  const [token] = useState(() => readAndClearHashToken());
  const [loading, setLoading] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(values: { password: string }) {
    setLoading(true);
    setError(null);
    try {
      await confirmPasswordReset(token, values.password);
      setDone(true);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : '重置失败，请重新获取邮件');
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
          <h2>设置新密码</h2>
          <p>重置成功后，所有设备都需要重新登录</p>
        </div>

        {!token ? (
          <Alert
            type="error"
            showIcon
            message="重置链接无效或已过期，请重新申请。"
            style={{ marginBottom: 16 }}
          />
        ) : null}
        {error ? (
          <Alert type="error" showIcon message={error} style={{ marginBottom: 16 }} />
        ) : null}
        {done ? (
          <>
            <Alert
              type="success"
              showIcon
              message="密码已更新，请使用新密码登录。"
              style={{ marginBottom: 16 }}
            />
            <button
              className="auth-submit"
              type="button"
              onClick={() => window.location.assign('/?login=1')}
            >
              去登录 <ArrowRightOutlined />
            </button>
          </>
        ) : null}

        {token && !done ? (
          <Form<{ password: string; confirmPassword: string }>
            className="auth-form"
            layout="vertical"
            onFinish={submit}
            requiredMark={false}
          >
            <Form.Item
              label="新密码"
              name="password"
              rules={[
                { required: true, message: '请输入新密码' },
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
              label="确认新密码"
              name="confirmPassword"
              dependencies={['password']}
              rules={[
                { required: true, message: '请再次输入新密码' },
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
            <button className="auth-submit" type="submit" disabled={loading}>
              {loading ? '提交中…' : '更新密码'} <ArrowRightOutlined />
            </button>
          </Form>
        ) : null}

        <p className="auth-modal__note">
          <button className="auth-link" type="button" onClick={onBackToLogin}>
            返回登录
          </button>
        </p>
      </div>
    </div>
  );
}
