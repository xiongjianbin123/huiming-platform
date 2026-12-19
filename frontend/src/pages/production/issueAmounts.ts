// Four-decimal ERP quantities; avoid binary floating point in allocation totals.
export function scaledAmount(value: unknown): bigint | null {
  if (typeof value !== 'string' || !/^\d+(?:\.\d+)?$/.test(value.trim())) return null
  const [whole, raw = ''] = value.trim().split('.')
  const fraction = raw.replace(/0+$/, '')
  if (fraction.length > 4 || whole.replace(/^0+/, '').length > 14) return null
  return BigInt(whole) * 10000n + BigInt(fraction.padEnd(4, '0') || '0')
}

export function amountText(value: bigint): string {
  const negative = value < 0n
  const positive = negative ? -value : value
  const fraction = (positive % 10000n).toString().padStart(4, '0').replace(/0+$/, '')
  return `${negative ? '-' : ''}${positive / 10000n}${fraction ? `.${fraction}` : ''}`
}

export function allocationTotal(values: string[]): bigint | null {
  let total = 0n
  for (const value of values) {
    if (!value.trim()) continue
    const parsed = scaledAmount(value)
    if (parsed === null) return null
    total += parsed
  }
  return total
}

export function issueError(detail: unknown, fallback: string): string {
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail)) return '提交数据未通过校验，请检查必填内容、数量精度和库存分配。'
  return fallback
}
