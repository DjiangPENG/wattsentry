import { ArrowLeftOutlined, ArrowRightOutlined, MailOutlined } from '@ant-design/icons';
import { Alert, Form, Input } from 'antd';
import { useState } from 'react';

import { ApiError, requestPasswordReset } from './api';
import { BrandMark } from './BrandMark';

interface ForgotPasswordPageProps {
  onBackToLogin: () => void;
}

export function ForgotPasswordPage({ onBackToLogin }: ForgotPasswordPageProps) {
  const [loading, setLoading] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(values: { email: string }) {
    setLoading(true);
    setError(null);
    try {
      await requestPasswordReset(values.email.trim());
      setSent(true);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : '发送失败，请稍后重试');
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
          <h2>找回密码</h2>
          <p>输入注册邮箱，我们会发送一封重置邮件</p>
        </div>

        {error ? (
          <Alert type="error" showIcon message={error} style={{ marginBottom: 16 }} />
        ) : null}
        {sent ? (
          <>
            <Alert
              type="success"
              showIcon
              message="如果该邮箱已注册，重置邮件已发送，请查收。"
              style={{ marginBottom: 16 }}
            />
            <button className="auth-submit" type="button" onClick={onBackToLogin}>
              返回登录 <ArrowRightOutlined />
            </button>
          </>
        ) : (
          <Form<{ email: string }>
            className="auth-form"
            layout="vertical"
            onFinish={submit}
            requiredMark={false}
          >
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
            <button className="auth-submit" type="submit" disabled={loading}>
              {loading ? '发送中…' : '发送重置邮件'} <ArrowRightOutlined />
            </button>
          </Form>
        )}

        <p className="auth-modal__note">
          <button className="auth-link" type="button" onClick={onBackToLogin}>
            <ArrowLeftOutlined /> 返回登录
          </button>
        </p>
      </div>
    </div>
  );
}
