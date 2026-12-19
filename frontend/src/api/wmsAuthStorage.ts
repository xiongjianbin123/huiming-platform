const TOKEN_KEY = 'wms_auth_token'
const USER_KEY = 'wms_auth_user'

export interface WmsAuthUser {
  id: number
  username: string
  displayName: string
  isAdmin: boolean
  isActive: boolean
}

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function getUser(): WmsAuthUser | null {
  const raw = localStorage.getItem(USER_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw) as WmsAuthUser
  } catch {
    return null
  }
}

export function getCurrentUser(): string {
  return getUser()?.displayName || ''
}

export function setSession(token: string, user: WmsAuthUser) {
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(USER_KEY, JSON.stringify(user))
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
}
