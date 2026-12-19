import { amountText } from '../production/issueAmounts'
function ledgerAmount(value: unknown) {
  if (value === null || value === undefined || typeof value === 'boolean') return null
  if (typeof value === 'number' && (!Number.isFinite(value) || !(Number.isSafeInteger(value) || Number.isSafeInteger(value * 10000)))) return null
  const match = String(value).match(/^(\d{1,26})(?:\.(\d*))?$/)
  if (!match) return null
  const fraction = (match[2] || '').replace(/0+$/, '')
  if (fraction.length > 4) return null
  return BigInt(match[1]) * 10000n + BigInt(fraction.padEnd(4, '0'))
}
export function ledgerQuantity(value: unknown) {
  const parsed = ledgerAmount(value)
  return parsed === null ? '待核实' : amountText(parsed)
}
export function candidateDifference(value: string | null) {
  if (value === null) return '暂不计算'
  const negative = value.startsWith('-')
  const parsed = ledgerAmount(negative ? value.slice(1) : value)
  return parsed === null ? '暂不计算' : (negative && parsed !== 0n ? '−' : '') + amountText(parsed)
}
