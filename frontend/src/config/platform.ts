import { localPeerUrl } from './localPeer.ts'

// Cloud preview/deployment can provide its own destination; URLs never carry credentials.
const factoryUrl = webDestination(import.meta.env?.VITE_FACTORY_URL) || (import.meta.env?.DEV
  ? localPeerUrl(window.location.origin, 5179)
  : 'https://xiongjianbin123.github.io/huiming-pcb-factory-site/')
const mesUrl = webDestination(import.meta.env?.VITE_MES_URL) || ''

export function assetUrl(path: string): string {
  const base = (import.meta.env?.BASE_URL || '/').replace(/\/$/, '')
  return `${base}/${path.replace(/^\//, '')}`
}

export const platformApps = [
  { id: 'home', name: '平台首页', href: '/', external: false },
  { id: 'manufacturing', name: '制造运营中心', href: '/manufacturing', external: false },
  { id: 'erp', name: 'ERP 经营管理', href: '/dashboard', external: false },
  { id: 'wms', name: 'WMS 仓储管理', href: '/wms/dashboard', external: false },
  { id: 'mes', name: '鸿云 MES', href: mesUrl, external: true },
  { id: 'factory', name: '汇铭生产基地', href: factoryUrl, external: true },
  { id: 'monitoring', name: '视频监控', href: '/monitoring', external: false },
] as const

export interface MonitoringConnection { name: string; url: string; loginUrl: string }

// These are navigation destinations only: never accept script URLs or embedded credentials.
export function webDestination(value: unknown): string {
  if (typeof value !== 'string' || !value.trim()) return ''
  try {
    const url = new URL(value.trim())
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) return ''
    return url.href
  } catch { return '' }
}

export function monitoringConnections(input: unknown): MonitoringConnection[] {
  if (!input || typeof input !== 'object' || !('monitoring' in input) || !Array.isArray(input.monitoring)) return []
  return input.monitoring.flatMap((entry: unknown) => {
    if (!entry || typeof entry !== 'object' || !('name' in entry) || !('url' in entry)) return []
    const url = webDestination(entry.url)
    const name = typeof entry.name === 'string' ? entry.name.trim().slice(0, 80) : ''
    const rawLogin = 'loginUrl' in entry ? entry.loginUrl : undefined
    const loginUrl = rawLogin === undefined || rawLogin === '' ? url : webDestination(rawLogin)
    return name && url && loginUrl ? [{ name, url, loginUrl }] : []
  })
}
