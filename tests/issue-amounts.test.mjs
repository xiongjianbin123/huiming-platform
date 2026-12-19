import assert from 'node:assert/strict'
import test from 'node:test'
import { scaledAmount, amountText, allocationTotal, issueError } from '../frontend/src/pages/production/issueAmounts.ts'
test('ERP allocation totals preserve fractions and large quantities exactly', () => {
  assert.equal(allocationTotal(['0.0001', '0.0002']), 3n)
  assert.equal(amountText(allocationTotal(['99999999999999.9998', '0.0001'])), '99999999999999.9999')
  assert.equal(scaledAmount('1.00000'), 10000n)
  assert.equal(amountText(-1n), '-0.0001')
})
test('validation payloads remain readable and never become React object children', () => {
  assert.equal(issueError('原单已变化', 'fallback'), '原单已变化')
  assert.equal(typeof issueError([{loc:['body'],msg:'invalid'}], 'fallback'), 'string')
  assert.equal(issueError(null, '请查询回执'), '请查询回执')
})
test('unusable source values are not silently rounded or coerced to zero', () => {
  for (const value of [null, '', 'NaN', 'Infinity', '-1', '1e3', '.5', '0.00001', '100000000000000']) assert.equal(scaledAmount(value), null)
  assert.equal(allocationTotal(['1','bad']), null)
  assert.equal(allocationTotal(['','0']),0n)
})
