import { createRouter, createWebHistory } from 'vue-router'
import SiteListView from './views/SiteListView.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', redirect: '/' },
    { path: '/', component: SiteListView },
  ],
})
