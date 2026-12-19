export interface SearchItem {
  kind: string; id: string; title: string; context: {label: string; value: string}[]
  status: string; recorded_at: string | null; source: string; matched_fields: string[]; exact: boolean; href: string
}
export interface SearchScope { kind: string; label: string; source: string; records: number | null; matches: number | null; state: 'available' | 'restricted' | 'unavailable' }
export interface SearchResult {
  q: string; kind: string; offset: number; limit: number; total: number; items: SearchItem[]
  has_more: boolean; scopes: SearchScope[]; checked_at: string; partial: boolean; basis: string
}
