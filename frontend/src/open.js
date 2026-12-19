export function servicePath(url) {
  try {
    const parsed = new URL(url, window.location.origin)
    if (parsed.origin !== window.location.origin) {
      return ''
    }
    if (!parsed.pathname.startsWith('/p/') && !parsed.pathname.startsWith('/s/')) {
      return ''
    }
    return parsed.pathname + parsed.search + parsed.hash
  } catch (error) {
    return ''
  }
}

export function isMobileClient() {
  const ua = navigator.userAgent || ''
  if (/Android|webOS|iPhone|iPod|iPad|BlackBerry|IEMobile|Opera Mini|Mobile|Tablet/i.test(ua)) {
    return true
  }
  return navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1
}
