/* ============================================================
 * api/index.js — 数据访问层（阶段八：真实后端接口）
 *
 * 对齐《需求文档 V2.2》：基于开放数据的零食标签结构化与查询系统
 * 所有函数返回 Promise，数据结构与原先 mock.js 完全同构，
 * 因此 9 个视图组件无需改动即可显示数据库真实数据。
 *
 * 后端：backend/server.py（http://127.0.0.1:8080），Vite 代理 /api -> 8080。
 * token 存 localStorage，写操作自动带 Authorization 头。
 * 注意：系统只输出客观事实/知识科普/个人提示，不做违法定性 (NFR-10)。
 * ============================================================ */
import axios from 'axios'

export const http = axios.create({
  baseURL: '/api',
  timeout: 60000,
})

const TOKEN_KEY = 'snack_api_token'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || ''
}
export function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

// 每次请求注入 token（登录接口本身不需要，带上也无害）
http.interceptors.request.use((config) => {
  const token = getToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// ---------- 认证 ----------
export const login = (username, password) =>
  http.post('/auth/login', { username, password }).then(r => r.data)
export const logout = () =>
  http.post('/auth/logout').then(r => r.data).finally(() => setToken(''))
export const getMe = () => http.get('/auth/me').then(r => r.data)
export const getHealth = () => http.get('/health').then(r => r.data)

// ---------- 只读接口（结构同 mock） ----------
export const getStats = () => http.get('/stats').then(r => r.data)
export const getDataSources = () => http.get('/data-sources').then(r => r.data)
export const getCrawlTasks = () => http.get('/crawl-tasks').then(r => r.data)
export const getProducts = (params) => http.get('/products', { params }).then(r => r.data)
export const getAdditives = () => http.get('/additives').then(r => r.data)
export const getPendingIngredients = () => http.get('/pending-ingredients').then(r => r.data)
export const getUserRules = () => http.get('/user-rules').then(r => r.data)
export const getInterpretRuns = () => http.get('/interpret-runs').then(r => r.data)
export const getInterpretResults = (params) => http.get('/interpret-results', { params }).then(r => r.data)
export const getStatsCharts = () => http.get('/stats-charts').then(r => r.data)
export const getUsers = () => http.get('/users').then(r => r.data)
export const getLogs = () => http.get('/logs').then(r => r.data)
export const getSchedules = () => http.get('/schedules').then(r => r.data)

// ---------- 写操作（ADMIN / DATA_OPS） ----------
export const toggleRule = (id) => http.post(`/rules/${id}/toggle`).then(r => r.data)
export const manualConfirm = (payload) => http.post('/manual-confirm', payload).then(r => r.data)
export const runInterpret = (payload) => http.post('/interpret/run', payload).then(r => r.data)
export const triggerCrawl = (payload) => http.post('/crawl/trigger', payload).then(r => r.data)
