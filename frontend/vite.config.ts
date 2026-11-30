import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  const backendHost = env.VITE_BACKEND_HOST || '127.0.0.1';
  const backendPort = env.VITE_BACKEND_PORT || '8300';

  const proxy = {
    '/api': {
      target: `http://${backendHost}:${backendPort}`,
      changeOrigin: true,
    },
  };

  return {
    plugins: [react()],
    server: {
      host: '0.0.0.0',
      port: 5173,
      allowedHosts: ['192.168.20.141', 'DJP', 'localhost', '127.0.0.1'],
      proxy,
    },
    preview: {
      host: '0.0.0.0',
      port: 8088,
      // 局域网通过主机 IP 或计算机名访问；防火墙已限制在 192.168.20.0/22
      allowedHosts: ['192.168.20.141', 'DJP', 'localhost', '127.0.0.1'],
      proxy,
    },
  };
});
