export const defaultPageOptions = [
  { value: '/articles', label: '文章' },
  { value: '/words', label: '单词' },
  { value: '/memorize', label: '背单词' },
  { value: '/word-search', label: '选词' },
  { value: '/?view=home', label: '主页' },
] as const
export function resolveDefaultPage(value: unknown): string {
  return defaultPageOptions.some(option => option.value === value) ? value as string : '/articles'
}
