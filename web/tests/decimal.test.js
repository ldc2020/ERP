import test from 'node:test'
import assert from 'node:assert/strict'
import { isQuantity, lineAmount, sumAmounts } from '../src/modules/common/decimal.js'

test('line amounts round half up to cents without floating point drift', () => {
  assert.equal(lineAmount('10.500', '200'), '2100.00')
  assert.equal(lineAmount('3.250', '320'), '1040.00')
  assert.equal(lineAmount('0.001', '0.0050'), '0.00')
  assert.equal(lineAmount('1.005', '1'), '1.01')
  assert.equal(lineAmount('0.1', '0.2'), '0.02')
  assert.equal(lineAmount('2', ''), '')
  assert.equal(lineAmount('1.0001', '1'), '')
})

test('totals require every line to be priced', () => {
  assert.equal(sumAmounts(['2100.00', '0.10']), '2100.10')
  assert.equal(sumAmounts(['2100.00', '']), '')
  assert.equal(sumAmounts([]), '')
})

test('quantities must be positive with at most three decimals', () => {
  assert.ok(isQuantity('10.500'))
  assert.ok(!isQuantity('0'))
  assert.ok(!isQuantity('1.2345'))
  assert.ok(!isQuantity('abc'))
})
