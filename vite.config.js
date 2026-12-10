import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    // 阶段八：把 /api 代理到后端服务（backend/server.py），
    // 前端代码里写相对路径 /api/xxx，浏览器无跨域问题。
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8080',
        changeOrigin: true,
      },
    },
  },
})
