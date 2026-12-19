type ReviewVersion = {
  id: number; revision: number; content_sha256: string; status: string
  review_eligibility?: { can_approve: boolean; reason: string; current_account: string }
}
export type RouteActionTarget = { id: number; revision: number; content_sha256: string }

export function routeActionNeedsReload(error: unknown): boolean {
  const status = (error as { response?: { status?: number } } | null)?.response?.status
  return status === 403 || status === 409 || status === 503
}

export function routeReviewReason(detail: ReviewVersion | null, account: string): string {
  if (!detail || !account || !detail.review_eligibility || detail.review_eligibility.current_account !== account) return '当前核验身份与版本尚未读出，请重新读取。'
  if (detail.status !== 'pending_review') return '该版本已不处于待核验状态，请重新读取。'
  return detail.review_eligibility.can_approve ? '' : detail.review_eligibility.reason || '当前账号不能核验该版本。'
}

export function routeActionChanged(detail: ReviewVersion | null, target: RouteActionTarget | null, selected: number): boolean {
  return !detail || !target || detail.id !== selected || detail.id !== target.id
    || detail.revision !== target.revision || detail.content_sha256 !== target.content_sha256
}
