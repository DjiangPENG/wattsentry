import React from 'react';
import ReactDOM from 'react-dom/client';
import { ConfigProvider } from 'antd';
import 'antd/dist/reset.css';
import App from './App';
import './styles.css';

const FONT_STACK =
  '"PingFang SC", "Noto Sans SC", "Microsoft YaHei", "Segoe UI", Inter, sans-serif';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ConfigProvider
      theme={{
        token: {
          colorPrimary: '#1d7fb8',
          colorInfo: '#1d7fb8',
          colorLink: '#1d7fb8',
          colorText: '#131d24',
          colorTextSecondary: '#6c7a85',
          colorBorder: '#e1e7ec',
          colorBgContainer: '#ffffff',
          borderRadius: 10,
          borderRadiusLG: 16,
          controlHeight: 40,
          fontFamily: FONT_STACK,
        },
        components: {
          Button: {
            borderRadius: 999,
            fontWeight: 600,
            primaryShadow: 'none',
            defaultShadow: 'none',
          },
          Input: {
            borderRadius: 12,
            activeShadow: '0 0 0 4px rgba(29, 127, 184, 0.1)',
          },
          Modal: {
            borderRadiusLG: 24,
          },
          Segmented: {
            itemSelectedBg: '#0c151b',
            itemSelectedColor: '#f5f7f8',
            trackBg: '#e9eef2',
          },
        },
      }}
    >
      <App />
    </ConfigProvider>
  </React.StrictMode>,
);
