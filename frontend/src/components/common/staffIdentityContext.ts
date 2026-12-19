import { createContext } from 'react'
import type { WmsAuthUser } from '../../api/wmsAuthStorage'
export const StaffIdentity = createContext<WmsAuthUser | null>(null)
