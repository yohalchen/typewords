import { privateApi } from './account'

// Bound each request while retaining original sentence order and long-paragraph alignment.
export async function translateTexts(
  texts: string[],
  onProgress?: (completed: number, total: number) => void,
  signal?: AbortSignal,
  onPartial?: (translations: string[], completed: boolean[]) => void | Promise<void>
) {
  const pieces = texts.flatMap((text, owner) => {
    const chunks: { text: string; owner: number; part: number }[] = []
    let rest = text.trim()
    while (rest) {
      const characters = Array.from(rest)
      let end = Math.min(900, characters.length)
      if (end < characters.length) {
        const space = characters.lastIndexOf(' ', end)
        if (space > 450) end = space
      }
      chunks.push({ text: characters.slice(0, end).join(''), owner, part: chunks.length })
      rest = characters.slice(end).join('').trimStart()
    }
    return chunks
  })
  const output = texts.map(() => '')
  const received: (string | undefined)[][] = texts.map(() => [])
  const counts = texts.map((_, owner) => pieces.filter(piece => piece.owner === owner).length)
  for (let index = 0; index < pieces.length;) {
    if (signal?.aborted) throw new DOMException('已取消', 'AbortError')
    const batch: typeof pieces = []
    let size = 0
    while (index < pieces.length && batch.length < 6 && size + pieces[index].text.length <= 2700) {
      const piece = pieces[index++]
      batch.push(piece)
      size += piece.text.length
    }
    const result = await privateApi('translate', 'POST', { texts: batch.map(p => p.text) })
    if (signal?.aborted) throw new DOMException('已取消', 'AbortError')
    if (
      !Array.isArray(result.translations) ||
      result.translations.length !== batch.length ||
      result.translations.some(v => v !== null && typeof v !== 'string')
    )
      throw new Error('翻译结果不完整，请重试')
    batch.forEach((p, i) => {
      if (typeof result.translations[i] === 'string' && result.translations[i].trim())
        received[p.owner][p.part] = result.translations[i]
    })
    const completed = counts.map((count, owner) =>
      Array.from({ length: count }, (_, part) => !!received[owner][part]).every(Boolean)
    )
    completed.forEach((complete, owner) => {
      if (complete) output[owner] = received[owner].join('')
    })
    await onPartial?.([...output], completed)
    if (result.translations.some(value => value === null || !value.trim()))
      throw new Error(result.warning || '部分句子暂未翻译，成功部分已保存，可稍后重试')
    onProgress?.(index, pieces.length)
  }
  return output
}
