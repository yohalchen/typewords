export const DEFAULT_WORD_DICTIONARY_ID = 1001
export const DEFAULT_WORD_DICTIONARY_NAME = 'ecdict-basic3000'

type WordState = { studyIndex: number; bookList: Array<{ id?: string | number; enName?: string; custom?: boolean; system?: boolean }> }
export function initialDictionaryPlan(word: WordState): { kind: 'keep' | 'reuse' | 'add'; index: number } {
  const selected = Number.isInteger(word.studyIndex) && word.studyIndex >= 0 ? word.bookList[word.studyIndex] : null
  if (selected?.id !== undefined && selected?.id !== null && String(selected.id) !== '') return { kind: 'keep', index: word.studyIndex }
  const index = word.bookList.findIndex(book => !book.custom && !book.system && (String(book.id) === String(DEFAULT_WORD_DICTIONARY_ID) || book.enName === DEFAULT_WORD_DICTIONARY_NAME))
  return index >= 0 ? { kind: 'reuse', index } : { kind: 'add', index: -1 }
}
