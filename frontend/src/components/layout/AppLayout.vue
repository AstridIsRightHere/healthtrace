<script setup lang="ts">
// 主框架（布局路由）：四个一级 Tab + 其二级页面共用。
// 同一份 <nav>：移动端（<960px）固定在底部的 4 Tab 栏；桌面端（≥960px）变为左侧侧边栏，
// 额外显示品牌与“上传报告”主操作。核对/上传等专注流程不在此布局内（它们有自己的底部操作栏）。
// FR-018：管理员不访问患者数据，只显示“我的”Tab，隐藏“上传报告”。
import { computed } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { activeTab, NAV_ITEMS } from '../../utils/navigation'
import NavIcon from './NavIcon.vue'

const route = useRoute()
const auth = useAuthStore()
const current = computed(() => activeTab(route))
const isAdmin = computed(() => auth.user?.role === 'ADMIN')
const items = computed(() => (isAdmin.value ? NAV_ITEMS.filter((item) => item.tab === 'me') : NAV_ITEMS))
</script>

<template>
  <div class="app-shell">
    <nav class="app-nav" aria-label="主导航" data-testid="app-nav">
      <p class="brand app-nav-brand">HealthTrace</p>
      <ul class="app-nav-list">
        <li v-for="item in items" :key="item.tab">
          <RouterLink
            class="app-nav-link"
            :class="{ 'is-active': current === item.tab }"
            :to="{ name: item.routeName }"
            :aria-current="current === item.tab ? 'page' : undefined"
            data-testid="app-nav-link"
            :data-tab="item.tab"
          >
            <NavIcon :name="item.tab" />
            <span>{{ item.label }}</span>
          </RouterLink>
        </li>
      </ul>
      <RouterLink
        v-if="!isAdmin"
        class="btn-primary app-nav-upload"
        :to="{ name: 'report-upload' }"
        data-testid="app-nav-upload"
      >
        <span aria-hidden="true">＋</span> 上传报告
      </RouterLink>
    </nav>
    <div class="app-main" data-testid="app-main">
      <RouterView />
    </div>
  </div>
</template>
