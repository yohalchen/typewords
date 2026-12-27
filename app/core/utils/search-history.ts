export const SEARCH_HISTORY_LIMIT = 30
export function isEnglishSearchTerm(value: unknown): value is string {
  return typeof value === 'string' && /^[a-z][a-z' -]{0,39}$/i.test(value.trim())
}
export function englishSearchHistory(values: unknown): string[] {
  return Array.isArray(values)
    ? [...new Set(values.filter(isEnglishSearchTerm).map(word => word.trim().toLowerCase()))].slice(0, SEARCH_HISTORY_LIMIT)
    : []
}
