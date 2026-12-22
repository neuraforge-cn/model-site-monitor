import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  withCredentials: true,
  timeout: 60000,
})

http.interceptors.response.use(
  (response) => {
    const body = response.data
    if (body.code !== 0) {
      return Promise.reject(new Error(body.message || '请求失败'))
    }
    return body.data
  },
  (error) => {
    const status = error.response?.status
    const url = error.config?.url || ''
    if (status === 401 && !url.includes('/login') && !url.includes('/me') && window.location.pathname !== '/login') {
      const redirect = encodeURIComponent(window.location.pathname + window.location.search)
      window.location.href = '/login?redirect=' + redirect
    }
    const message = error.response?.data?.message || error.message || '请求失败'
    return Promise.reject(new Error(message))
  },
)

export function fetchSites() {
  return http.get('/sites')
}

export function issueAccess(path, ttlSeconds, framed = true) {
  const payload = { path, framed }
  if (ttlSeconds) {
    payload.ttl_seconds = ttlSeconds
  }
  return http.post('/p-access', payload)
}

export function login(username, password) {
  return http.post('/login', { username, password })
}

export function logout() {
  return http.post('/logout')
}

export function fetchMe() {
  return http.get('/me')
}

export function fetchOverview() {
  return http.get('/admin/overview')
}

export function scanNow() {
  return http.post('/admin/scan')
}

export function fetchAdminSites() {
  return http.get('/admin/sites')
}

export function fetchSiteAgentDoc(siteId) {
  return http.get(`/admin/sites/${siteId}/agent-doc`)
}

export function fetchAdminAssets(siteId, params) {
  return http.get(`/admin/sites/${siteId}/assets`, { params })
}

export function fetchWebapps() {
  return http.get('/admin/webapps')
}

export function fetchWebAgentDoc(name) {
  return http.get(`/admin/webapps/${name}/agent-doc`)
}

export function restartWebapp(name) {
  return http.post(`/admin/webapps/${name}/restart`)
}

export function stopSite(siteId) {
  return http.post(`/admin/sites/${siteId}/stop`)
}

export function startSite(siteId) {
  return http.post(`/admin/sites/${siteId}/start`)
}

export function deleteSite(siteId) {
  return http.delete(`/admin/sites/${siteId}`)
}

export function stopWebapp(name) {
  return http.post(`/admin/webapps/${name}/stop`)
}

export function startWebapp(name) {
  return http.post(`/admin/webapps/${name}/start`)
}

export function deleteWebapp(name) {
  return http.delete(`/admin/webapps/${name}`)
}

export function fetchUsers() {
  return http.get('/admin/users')
}

export function fetchMcpProjects(userId) {
  return http.get(`/admin/users/${userId}/mcp-projects`)
}

export function saveMcpProjects(userId, ids) {
  return http.put(`/admin/users/${userId}/mcp-projects`, ids)
}

export function createUser(username, password, role) {
  return http.post('/admin/users', { username, password, role })
}

export function resetUserPassword(userId, password) {
  return http.post(`/admin/users/${userId}/password`, { password })
}

export function deleteUser(userId) {
  return http.delete(`/admin/users/${userId}`)
}

export function fetchMcpInfo() {
  return http.get('/admin/mcp')
}

export function fetchMcpConfig() {
  return http.get('/admin/mcp/config')
}

export function issueMcpToken(userId) {
  return http.post(`/admin/mcp/users/${userId}/token`)
}

export function revokeMcpToken(userId) {
  return http.delete(`/admin/mcp/users/${userId}/token`)
}

export function fetchMcpLogs(params) {
  return http.get('/admin/mcp/logs', { params })
}
