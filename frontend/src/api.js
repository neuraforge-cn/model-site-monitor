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
    const message = error.response?.data?.message || error.message || '请求失败'
    if (status === 401 && window.location.pathname !== '/login') {
      window.location.assign('/login')
    }
    return Promise.reject(new Error(message))
  },
)

export function login(username, password) {
  return http.post('/login', { username, password })
}

export function logout() {
  return http.post('/logout')
}

export function currentUser() {
  return http.get('/me')
}

export function scanSites() {
  return http.post('/scan')
}

export function fetchSites() {
  return http.get('/sites')
}

export function fetchSite(siteId) {
  return http.get(`/sites/${siteId}`)
}

export function fetchAssets(siteId, params) {
  return http.get(`/sites/${siteId}/assets`, { params })
}

export function uploadModel(siteId, file) {
  const form = new FormData()
  form.append('file', file)
  return http.post(`/sites/${siteId}/assets`, form, { timeout: 300000 })
}

export function removeAsset(siteId, relPath) {
  return http.delete(`/sites/${siteId}/assets`, { params: { rel_path: relPath } })
}

export function deployProject(projectName, file, overwrite) {
  const form = new FormData()
  form.append('project_name', projectName)
  form.append('overwrite', overwrite ? 'true' : 'false')
  form.append('file', file)
  return http.post('/projects', form, { timeout: 300000 })
}

export function removeProject(siteId) {
  return http.delete(`/projects/${siteId}`)
}
