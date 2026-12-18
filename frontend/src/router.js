import { createRouter, createWebHistory } from 'vue-router'
import LoginView from './views/LoginView.vue'
import SiteListView from './views/SiteListView.vue'
import SiteDetailView from './views/SiteDetailView.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: LoginView },
    { path: '/', component: SiteListView },
    { path: '/sites/:id', component: SiteDetailView },
  ],
})
