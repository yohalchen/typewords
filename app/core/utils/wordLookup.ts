import { queryWord } from '../apis/words.ts'
import type { Word } from '../types/types.ts'

const lookupCache = new Map<string, Word | null>()

export interface WordLookupResolution {
  query: string
  candidates: string[]
  data: Word | null
}

export function stripWordPunctuation(word: string): string {
  return word.replace(/^[^a-zA-Z0-9]+|[^a-zA-Z0-9]+$/g, '')
}

export function normalizeWordForLookup(raw: string): string[] {
  const query = stripWordPunctuation(raw.trim().replace(/[’‘]/g, "'"))
  if (!query) return []
  const low = query.toLowerCase()
  const out = new Set([query, low])
  const contractions: Record<string, string> = { "can't": 'can', "won't": 'will', "shan't": 'shall', "ain't": 'be' }
  if (contractions[low]) out.add(contractions[low])
  else if (low.endsWith("n't")) out.add(low.slice(0, -3))
  else if (/'(s|re|ve|ll|d|m)$/.test(low)) out.add(low.replace(/'(s|re|ve|ll|d|m)$/, ''))
  return [...out]
}

/** Keep the clicked spelling for display; try normalized dictionary candidates in order. */
export async function resolveWordLookup(rawWord: string): Promise<WordLookupResolution> {
  const query = rawWord.trim()
  const candidates = normalizeWordForLookup(rawWord)
  if (!query) return { query: '', candidates, data: null }

  if (lookupCache.has(query)) {
    return { query, candidates, data: lookupCache.get(query) ?? null }
  }

  for (const word of candidates) {
    const res = await queryWord({ word })
    if (!res.success && res.code !== 404) throw new Error(res.msg || '查词服务暂不可用，请重试')
    if (res.success && res.data) {
      lookupCache.set(query, res.data)
      return { query, candidates, data: res.data }
    }
  }
  // Never cache transport errors as dictionary misses.
  lookupCache.set(query, null)
  return { query, candidates, data: null }
}

export function splitEnglishText(text: string): { text: string; isWord: boolean }[] {
  if (!text) return []
  const tokens: { text: string; isWord: boolean }[] = []
  const regex = /[a-zA-Z]+(?:'[a-zA-Z]+)?|[^a-zA-Z]+/g
  let match: RegExpExecArray | null
  while ((match = regex.exec(text)) !== null) {
    const token = match[0]
    tokens.push({ text: token, isWord: /[a-zA-Z]/.test(token) })
  }
  return tokens
}

function escapeRegExp(string: string): string {
  return string.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

export function getWordRegexes(word: string): RegExp[] {
  const normalized = word.trim().toLowerCase()
  if (!normalized) return []
  const escaped = escapeRegExp(normalized)
  const patterns = [
    `\\b${escaped}\\b`,
    `\\b${escaped}s\\b`,
    `\\b${escaped}es\\b`,
    `\\b${escaped}ed\\b`,
    `\\b${escaped}ing\\b`,
  ]
  return Array.from(new Set(patterns)).map(pattern => new RegExp(pattern, 'gi'))
}

/** 判断单个 token 是否为目标单词（含常见变形），逻辑与 SentenceHightLightWord 一致 */
export function isHighlightToken(token: string, highlightWord: string): boolean {
  if (!highlightWord.trim()) return false
  const regexes = getWordRegexes(highlightWord)
  return regexes.some(regex => {
    regex.lastIndex = 0
    return regex.test(token)
  })
}

/** 生成与 SentenceHightLightWord 相同的高亮 HTML */
export function buildHighlightedHtml(
  text: string,
  highlightWord: string,
  options: { highLight?: boolean; dictation?: boolean } = {}
): string {
  if (!text || !highlightWord) return text

  const classNames = [options.highLight !== false ? 'highlight-word' : '', options.dictation ? 'word-shadow' : '']
    .filter(Boolean)
    .join(' ')
  const wrap = (match: string) => `<span class="${classNames}">${match}</span>`

  return getWordRegexes(highlightWord).reduce((result, regex) => result.replace(regex, wrap), text)
}
