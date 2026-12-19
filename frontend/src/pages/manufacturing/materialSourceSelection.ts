import type { MaterialSource } from '../../api/manufacturing'

export type MaterialSourceTarget = { source: 'erp' | 'wms'; id: number }

export function materialSourceMatches(target: MaterialSourceTarget | null, record: MaterialSource | null) {
  return !!target && !!record && Number.isSafeInteger(target.id) && target.id > 0
    && record.source === target.source && record.id === target.id
    && typeof record.fingerprint === 'string' && /^[a-f0-9]{64}$/.test(record.fingerprint)
}

export function materialSourceNeedsReload(error: unknown) {
  const status = (error as {response?: {status?: number}})?.response?.status
  return status === 403 || status === 404 || status === 409 || status === 503
}

export function materialSourceLocation(record: MaterialSource) {
  const readable = (value: unknown) => typeof value === 'string' ? value : ''
  if (record.source === 'erp') return [readable(record.warehouse_name) || readable(record.location),
    readable(record.warehouse_code) ? `仓库 ${record.warehouse_code}` : '', readable(record.bin) ? `库位 ${record.bin}` : ''].filter(Boolean).join(' / ') || '仓库与库位未提供'
  if (record.source === 'wms') return readable(record.location) ? `台账库位 ${record.location}` : '台账库位未提供'
  return '原物料位置待核查'
}
