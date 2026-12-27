import { privateApi } from '../utils/account'
import type { Word } from '../types'

export async function queryWord(params?: { word: string }): Promise<{ success: boolean; code: number; data: Word | null; msg: string }> {
  const word = params?.word?.trim()
  if (!word) return { success: false, code: 400, data: null, msg: '请输入单词' }
  try {
    return await privateApi('dictionary/lookup?' + new URLSearchParams({ word }))
  } catch (error) {
    return { success: false, code: 500, data: null, msg: error instanceof Error ? error.message : '查词失败' }
  }
}
