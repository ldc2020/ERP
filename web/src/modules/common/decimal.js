// 用整数运算预览金额，避免浮点误差。数量最多 3 位小数，单价最多 4 位小数，行金额四舍五入到分。
// 最终金额以后端计算结果为准。

function parse(value, scale) {
  if (value === null || value === undefined) return null
  const match = /^(-?)(\d*)(?:\.(\d*))?$/.exec(String(value).trim())
  if (!match || (match[2] === '' && !match[3])) return null
  const [, sign, integer, fraction = ''] = match
  if (fraction.length > scale) return null
  const digits = BigInt((integer || '0') + fraction.padEnd(scale, '0'))
  return sign ? -digits : digits
}

function format(scaled, scale) {
  const negative = scaled < 0n
  const text = (negative ? -scaled : scaled).toString().padStart(scale + 1, '0')
  const result = scale ? `${text.slice(0, -scale)}.${text.slice(-scale)}` : text
  return negative ? `-${result}` : result
}

export function lineAmount(quantity, unitPrice) {
  const q = parse(quantity, 3)
  const p = parse(unitPrice, 4)
  if (q === null || p === null) return ''
  const product = q * p
  const divisor = 10n ** 5n
  const negative = product < 0n
  const absolute = negative ? -product : product
  let cents = absolute / divisor
  if ((absolute % divisor) * 2n >= divisor) cents += 1n
  return format(negative ? -cents : cents, 2)
}

export function sumAmounts(amounts) {
  if (!amounts.length || amounts.some(amount => parse(amount, 2) === null)) return ''
  return format(amounts.reduce((total, amount) => total + parse(amount, 2), 0n), 2)
}

export function isQuantity(value) {
  const scaled = parse(value, 3)
  return scaled !== null && scaled > 0n
}
