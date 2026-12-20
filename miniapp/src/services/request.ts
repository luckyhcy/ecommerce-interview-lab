import Taro from '@tarojs/taro'

export function apiBase() {
  if (process.env.TARO_ENV === 'h5') return ''
  return 'http://127.0.0.1:8000'
}

export function getToken() {
  return Taro.getStorageSync('token') || ''
}

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

export async function request<T>(
  url: string,
  options: { method?: Method; data?: Record<string, unknown> | unknown[]; header?: Record<string, string> } = {}
): Promise<T> {
  const token = getToken()
  const res = await Taro.request({
    url: `${apiBase()}${url}`,
    method: options.method || 'GET',
    data: options.data,
    header: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.header || {})
    }
  })
  const status = res.statusCode || 0
  if (status === 401) {
    Taro.removeStorageSync('token')
    Taro.navigateTo({ url: '/packageUser/pages/login/index' })
    throw new Error('请先登录')
  }
  if (status >= 400) {
    const data = res.data as { message?: string; detail?: string }
    const message = data?.message || data?.detail || '请求失败'
    Taro.showToast({ title: String(message).slice(0, 18), icon: 'none' })
    throw new Error(String(message))
  }
  return res.data as T
}

export function ensureLogin() {
  if (!getToken()) {
    Taro.navigateTo({ url: '/packageUser/pages/login/index' })
    return false
  }
  return true
}

export function yuan(cents: number) {
  return (cents / 100).toFixed(2)
}
