import { createStore, get as read, set as write, del as remove, update as modify } from 'idb-keyval'
let owner: number | null = null
const stores = new Map<number, ReturnType<typeof createStore>>()
export function activateAccount(id: number | null) { owner = id }
export function accountId() { return owner }
export function accountStorageKey(key: string) { return `typewords:user:${owner ?? 'guest'}:${key}` }
function scopedStore() {
  if (!owner) throw new Error('请先登录并验证邮箱')
  if (!stores.has(owner)) stores.set(owner, createStore(`typewords-user-${owner}`, 'private-data'))
  return stores.get(owner)!
}
export async function get<T = any>(key: IDBValidKey): Promise<T | undefined> {
  if (!owner) return undefined
  return read<T>(key, scopedStore())
}
export async function set(key: IDBValidKey, value: any) { return write(key, value, scopedStore()) }
export async function del(key: IDBValidKey) { return remove(key, scopedStore()) }
export async function update<T = any>(key: IDBValidKey, updater: (value: T | undefined) => T) { return modify(key, updater, scopedStore()) }
