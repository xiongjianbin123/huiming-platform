type LotEvidence = {expires_on: string | null; holds?: {id: number; status: string}[]}
const validDate = (value: string) => /^\d{4}-\d{2}-\d{2}$/.test(value) && Number.isFinite(Date.parse(value+'T00:00:00Z')) && new Date(value+'T00:00:00Z').toISOString().slice(0,10) === value

export function materialLinkCheck(lot: LotEvidence | null, occurredOn: string, today: string) {
  const reasons: string[] = [], notes: string[] = []
  if (!lot) return {blocked:true,reasons:['请先选择并读取实际物料批次。'],notes,holdIds:[] as number[]}
  const holdIds = lot.holds?.filter(h=>h.status!=='closed').map(h=>h.id) || []
  if (!Array.isArray(lot.holds)) reasons.push('批次隔离依据暂不可读取，请重新选择批次。')
  if (holdIds.length) reasons.push('该批次仍有未结束的隔离记录，请先核查原处置依据。')
  if (!validDate(occurredOn) || !validDate(today)) reasons.push('请填写有效的实际装配日期。')
  else if (occurredOn > today) reasons.push('实际装配日期不能晚于今天。')
  if (lot.expires_on) {
    if (!validDate(lot.expires_on)) reasons.push('批次有效期记录无法核对，请进入原批次档案检查。')
    else if (validDate(occurredOn) && occurredOn > lot.expires_on) reasons.push('实际装配日期晚于该批次有效期，不能保存关联。')
    else if (validDate(today) && today > lot.expires_on) notes.push('该批次目前已过期；这里只能据实补录有效期内已经发生的装配。')
  } else notes.push('未登记有效期，请按正式来料与工艺依据核对，不能据此推定无限期可用。')
  return {blocked:reasons.length>0,reasons,notes,holdIds}
}
