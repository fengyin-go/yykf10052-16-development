import { createRouter, createWebHistory } from 'vue-router'

import HandoffView from '@/views/HandoffView.vue'
import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 交接包办理有专用工作台，固定路径必须排在 /:moduleKey 通配路由之前。
    { path: '/handoff', name: 'handoff', component: HandoffView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
