import test from 'node:test'
import assert from 'node:assert/strict'
import { initialDictionaryPlan } from '../app/core/utils/default-dictionary.ts'
const system = [{id:'wordCollect',system:true},{id:'wordWrong',system:true},{id:'wordKnown',system:true}]
test('new and invalid selections install the default without selecting a system book', () => {
  assert.deepEqual(initialDictionaryPlan({studyIndex:-1,bookList:system}),{kind:'add',index:-1})
  assert.deepEqual(initialDictionaryPlan({studyIndex:9,bookList:system}),{kind:'add',index:-1})
})
test('a selected different dictionary is preserved', () => {
  const state={studyIndex:3,bookList:[...system,{id:1002,lastLearnIndex:125}]}
  assert.deepEqual(initialDictionaryPlan(state),{kind:'keep',index:3})
  assert.equal(state.bookList[3].lastLearnIndex,125)
})
test('a lost selection reuses the existing default and its progress instead of duplicating it', () => {
  const state={studyIndex:-1,bookList:[...system,{id:1001,enName:'ecdict-basic3000',lastLearnIndex:87}]}
  assert.deepEqual(initialDictionaryPlan(state),{kind:'reuse',index:3})
  assert.equal(state.bookList[3].lastLearnIndex,87)
})
test('user-selected custom or system dictionaries are not overwritten', () => {
  assert.equal(initialDictionaryPlan({studyIndex:3,bookList:[...system,{id:'custom-dict-one',custom:true}]}).kind,'keep')
  assert.equal(initialDictionaryPlan({studyIndex:0,bookList:system}).kind,'keep')
})
