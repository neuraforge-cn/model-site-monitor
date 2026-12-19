import { createRouter, createWebHistory } from 'vue-router'
import { fetchMe } from './api'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: () => import('./views/SiteListView.vue') },
    { path: '/login', component: () => import('./views/LoginView.vue') },
    {
      path: '/admin',
      component: () => import('./views/admin/AdminLayout.vue'),
      children: [
        { path: '', component: () => import('./views/admin/AdminOverview.vue') },
        { path: 'services', component: () => import('./views/admin/AdminServices.vue') },
        { path: 'assets', component: () => import('./views/admin/AdminAssets.vue') },
        { path: 'users', component: () => import('./views/admin/AdminUsers.vue') },
        { path: 'mcp', component: () => import('./views/admin/AdminMcp.vue') },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: () => ({ path: '/', query: {} }) },
  ],
})

function loginRedirect(to) {
  return { path: '/login', query: { redirect: to.fullPath } }
}

router.beforeEach(async (to) => {
  if (to.path === '/login') {
    try {
      await fetchMe()
      const redirect = typeof to.query.redirect === 'string' ? to.query.redirect : '/'
      return redirect.startsWith('/') && !redirect.startsWith('//') ? redirect : '/'
    } catch (error) {
      return true
    }
  }
  try {
    const me = await fetchMe()
    if (to.path.startsWith('/admin') && me.role !== 'admin' && to.path !== '/admin/mcp') {
      return '/'
    }
    return true
  } catch (error) {
    return loginRedirect(to)
  }
})
