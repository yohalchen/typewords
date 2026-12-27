import md5 from 'md5'
export function translationSourceHash(text: string) {
  const normalized = text
    .trim()
    .split('\n\n')
    .filter(p => p.trim())
    .map(p =>
      p
        .trim()
        .split('\n')
        .filter(Boolean)
        .map(line => line.trim())
        .join('\n')
    )
    .join('\n\n')
  return md5(normalized)
}
export function readArticleTranslations(
  article: { text: string; textTranslate: string; translationLayout?: number[]; translationSourceHash?: string },
  widths: number[]
) {
  if (
    article.translationSourceHash === translationSourceHash(article.text) &&
    JSON.stringify(article.translationLayout) === JSON.stringify(widths)
  ) {
    const flat = (article.textTranslate || '').split('\n')
    let cursor = 0
    return widths.map(width => {
      const row = Array.from({ length: width }, (_, i) => flat[cursor + i] || '')
      cursor += width + 1
      return row
    })
  }
  const parts = (article.textTranslate || '').split('\n\n')
  return widths.map((width, i) => {
    const row = (parts[i] || '').split('\n')
    return Array.from({ length: width }, (_, j) => row[j] || '')
  })
}
