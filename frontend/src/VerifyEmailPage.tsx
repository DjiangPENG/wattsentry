import { ArrowRightOutlined } from '@ant-design/icons';
import { Alert, Spin } from 'antd';
import { useEffect, useState } from 'react';

import { confirmEmailVerification } from './api';
import { BrandMark } from './BrandMark';
import { readAndClearHashToken } from './hashToken';

type State = 'pending' | 'success' | 'error';

export function VerifyEmailPage() {
  const [state, setState] = useState<State>('pending');

  useEffect(() => {
    const token = readAndClearHashToken();
    if (!token) {
      setState('error');
      return;
    }
    confirmEmailVerification(token)
      .then(() => setState('success'))
      .catch(() => setState('error'));
  }, []);

  return (
    <div className="auth-page">
      <div className="auth-page__card">
        <div className="auth-modal__brand">
          <BrandMark size={42} />
        </div>
        <div className="auth-modal__header">
          <h2>邮箱验证</h2>
          <p>{state === 'pending' ? '正在验证，请稍候' : '验证结果'}</p>
        </div>

        {state === 'pending' ? <Spin size="large" /> : null}
        {state === 'success' ? (
          <>
            <Alert
              type="success"
              showIcon
              message="邮箱验证成功。"
              style={{ marginBottom: 16 }}
            />
            <button
              className="auth-submit"
              type="button"
              onClick={() => window.location.assign('/')}
            >
              回到首页 <ArrowRightOutlined />
            </button>
          </>
        ) : null}
        {state === 'error' ? (
          <>
            <Alert
              type="error"
              showIcon
              message="验证链接无效或已过期，请重新发送验证邮件。"
              style={{ marginBottom: 16 }}
            />
            <button
              className="auth-submit"
              type="button"
              onClick={() => window.location.assign('/')}
            >
              回到首页 <ArrowRightOutlined />
            </button>
          </>
        ) : null}
      </div>
    </div>
  );
}
