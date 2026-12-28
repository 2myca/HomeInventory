// Test-only EAN-13 / UPC-A encoder, written from the published GS1 tables.
// Deliberately independent of zxing-wasm, so a decode is a real check rather
// than the library agreeing with its own writer. Never import from app code.
// Seven modules per digit, 1 = bar.
const L = ['0001101', '0011001', '0010011', '0111101', '0100011', '0110001', '0101111', '0111011', '0110111', '0001011']
const R = L.map(code => code.replace(/./g, bit => bit === '1' ? '0' : '1'))
const G = R.map(code => [...code].reverse().join(''))
// The first digit is not drawn; it selects L or G for the six left digits.
const PARITY = ['LLLLLL', 'LLGLGG', 'LLGGLG', 'LLGGGL', 'LGLLGG', 'LGGLLG', 'LGGGLL', 'LGLGLG', 'LGLGGL', 'LGGLGL']

/** 95 modules for 13 digits, or 12 for UPC-A (EAN-13 with a leading zero). */
export function eanModules(code) {
  const digits = (code.length === 12 ? '0' + code : code).split('').map(Number)
  if (digits.length !== 13 || digits.some(digit => !Number.isInteger(digit))) throw new Error('Expected 12 or 13 digits')
  const sum = digits.slice(0, 12).reduce((total, digit, index) => total + digit * (index % 2 ? 3 : 1), 0)
  if ((10 - sum % 10) % 10 !== digits[12]) throw new Error('Wrong check digit')
  const left = digits.slice(1, 7).map((digit, index) => (PARITY[digits[0]][index] === 'L' ? L : G)[digit]).join('')
  const right = digits.slice(7).map(digit => R[digit]).join('')
  return '101' + left + '01010' + right + '101'
}

/** 67 modules for an 8-digit EAN-8. */
export function ean8Modules(code) {
  const digits = code.split('').map(Number)
  if (digits.length !== 8 || digits.some(digit => !Number.isInteger(digit))) throw new Error('Expected 8 digits')
  const sum = digits.slice(0, 7).reduce((total, digit, index) => total + digit * (index % 2 ? 1 : 3), 0)
  if ((10 - sum % 10) % 10 !== digits[7]) throw new Error('Wrong check digit')
  return '101' + digits.slice(0, 4).map(digit => L[digit]).join('') + '01010' + digits.slice(4).map(digit => R[digit]).join('') + '101'
}
