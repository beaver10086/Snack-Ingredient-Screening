<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAV } from './router'
import { login, logout, getMe, getToken, setToken } from './api'

const route = useRoute()
const router = useRouter()

// 阶段八：后端会话校验（PBKDF2 密码 + token），localStorage 只存 token
const loggedIn = ref(false)
const showLogin = ref(false)
const loginUser = ref('')
const loginPass = ref('')
const loginError = ref('')
const loginBusy = ref(false)
const currentUser = ref(null)

onMounted(async () => {
  if (!getToken()) return
  try {
    const data = await getMe()
    loggedIn.value = true
    currentUser.value = data.user
  } catch (e) {
    setToken('') // token 失效，回到访客态
    if (route.meta.admin) router.push('/filter') // 路由同步回访客页，避免布局与路由错乱
  }
})

const pageTitle = computed(() => route.meta.title || '仪表盘')

async function doLogin() {
  if (loginBusy.value) return
  loginBusy.value = true
  loginError.value = ''
  try {
    const data = await login(loginUser.value.trim(), loginPass.value)
    setToken(data.token)
    currentUser.value = data.user
    loggedIn.value = true
    showLogin.value = false
    loginUser.value = ''
    loginPass.value = ''
    router.push('/dashboard')
  } catch (e) {
    loginError.value = e.response?.data?.error || '无法连接后端服务，请确认已启动'
  } finally {
    loginBusy.value = false
  }
}

async function doLogout() {
  try { await logout() } catch (e) { /* 后端不可达也允许本地退出 */ }
  loggedIn.value = false
  currentUser.value = null
  router.push('/')
}
</script>

<template>
  <!-- ============ 访客网站：打开即查询，不标注"前台" ============ -->
  <div v-if="!loggedIn" class="public-site">
    <header class="public-header">
      <div class="public-header-inner">
        <router-link to="/" class="public-brand">
          <span class="public-brand-icon">🍬</span>
          <span>零食标签数据与查询系统</span>
        </router-link>
        <nav class="public-nav">
          <router-link to="/" class="public-nav-link" :class="{ active: route.path === '/' || route.path === '/filter' }">按需求筛选</router-link>
        </nav>
        <button class="btn-login" @click="showLogin = true">分析员登录</button>
      </div>
    </header>

    <main class="public-main">
      <router-view />
    </main>

    <footer class="public-footer">
      数据来自公开渠道，仅供课程研究 · 客观信息呈现，不构成合规判定或健康建议
    </footer>
  </div>

  <!-- ============ 管理后台：分析员登录后可见 ============ -->
  <div v-else class="layout">
    <aside class="sidebar">
      <div class="logo">
        <span class="logo-icon">🍬</span>
        <div>
          <div class="logo-title">零食标签数据与查询系统</div>
        </div>
      </div>
      <nav class="nav">
        <template v-for="(group, gi) in NAV" :key="gi">
          <div v-if="group.group" class="nav-group">{{ group.group }}</div>
          <router-link
            v-for="item in group.items"
            :key="item.path"
            :to="item.path"
            class="nav-item"
            :class="{ active: route.path === item.path }"
          >
            {{ item.icon }} {{ item.title }}
          </router-link>
        </template>
      </nav>
      <div class="sidebar-footer">数据来自公开渠道 · 仅供课程研究<br>客观信息呈现 · 不构成合规判定</div>
    </aside>

    <main class="main">
      <header class="topbar">
        <h1>{{ pageTitle }}</h1>
        <div class="topbar-right">
          <span class="user-badge">👤 {{ currentUser?.nickname || '分析员' }}（{{ currentUser?.role_code || '—' }}）</span>
          <button class="btn-logout" @click="doLogout">退出登录</button>
        </div>
      </header>
      <div class="content">
        <router-view />
      </div>
    </main>
  </div>

  <!-- ============ 登录弹窗 ============ -->
  <div v-if="showLogin" class="modal-mask" @click.self="showLogin = false">
    <div class="modal">
      <div class="modal-title">分析员登录</div>
      <div class="modal-sub">登录后进入数据管理后台</div>
      <input v-model="loginUser" type="text" placeholder="账号" @keyup.enter="doLogin">
      <input v-model="loginPass" type="password" placeholder="密码" @keyup.enter="doLogin">
      <div v-if="loginError" class="modal-error">{{ loginError }}</div>
      <div class="modal-actions">
        <button class="btn" @click="showLogin = false">取消</button>
        <button class="btn btn-primary" :disabled="loginBusy" @click="doLogin">{{ loginBusy ? '登录中…' : '登录' }}</button>
      </div>
      <div class="modal-hint">演示账号：analyst / 123456（只读）· admin / admin123（可写）· data_ops / ops123（可写）<br>密码经 PBKDF2 哈希存于数据库，由后端校验</div>
    </div>
  </div>
</template>
