import axios from 'axios'
import { message } from 'antd'
import { getToken, clearSession } from './wmsAuthStorage'
import { isStaffApi } from './staffPaths'
import { isTransientReadFailure } from '../components/common/recoveringReader'

declare module 'axios' {
  interface AxiosRequestConfig { quietConnectionErrors?: boolean }
}

const client = axios.create({
  baseURL: '',
  timeout: 30000,
})

const isWmsUrl = isStaffApi
const isWmsLoginUrl = (url: string) => url.startsWith('/api/wms/auth/login')

client.interceptors.request.use((config) => {
  const url = config.url || ''
  if (isWmsUrl(url) && !isWmsLoginUrl(url)) {
    const token = getToken()
    if (token) {
      config.headers = config.headers || {}
      config.headers.Authorization = `Bearer ${token}`
    }
  }
  return config
})

client.interceptors.response.use(
  (response) => response,
  (error) => {
    const url = error.config?.url || ''
    if (error.response?.status === 401 && isWmsUrl(url) && !isWmsLoginUrl(url)) {
      clearSession()
      if (!window.location.pathname.startsWith('/wms/login')) {
        window.location.assign('/wms/login?return=' + encodeURIComponent(window.location.pathname + window.location.search))
      }
      return Promise.reject(error)
    }
    if (axios.isCancel(error) || (error.config?.method === 'get' && error.config?.quietConnectionErrors && isTransientReadFailure(error))) return Promise.reject(error)
    const detail = error.response?.data?.detail
    const msg = Array.isArray(detail) ? detail.map((item: { msg: string }) => item.msg).join('；') : detail || error.message || '服务器错误'
    message.error(String(msg))
    return Promise.reject(error)
  }
)

export default client
