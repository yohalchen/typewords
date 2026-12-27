import type { Article, Sentence } from '../types'
import { TranslateEngine } from '../types'

export function getSentenceAllTranslateText(article: Article) {
  const sections = article.sections.map(section => section.map(s => s.translate?.trim() || '').join('\n'))
  return sections.some(text => text.trim()) ? sections.join('\n\n') : ''
}

export function getSentenceAllText(article: Article) {
  return article.sections
    .map(v =>
      v
        .map(s => s.text)
        .filter(v => v)
        .join('\n')
    )
    .filter(v => v)
    .join('\n\n')
}

/***
 * @desc
 * @param article 文章实体
 * @param translateEngine 翻译引擎
 * @param allShow 是否翻译完所有之后才显示
 * @param progressCb 进度回调
 * */
export async function getNetworkTranslate(
  article: Article,
  translateEngine: TranslateEngine,
  allShow: boolean = false,
  progressCb?: (val: number) => void
) {
  const { translateTexts } = await import('../utils/translate-text')
  const sentences = article.sections.flat().filter(s => !s.translate?.trim())
  for (let i = 0; i < sentences.length; i += 6) {
    const batch = sentences.slice(i, i + 6)
    const translated = await translateTexts(batch.map(s => s.text))
    batch.forEach((s, j) => {
      s.translate = translated[j]
    })
    article.textTranslate = getSentenceAllTranslateText(article)
    progressCb?.(Math.round((100 * Math.min(i + 6, sentences.length)) / sentences.length))
  }
  progressCb?.(100)
  return true
}
