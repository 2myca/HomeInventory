import { create } from 'qrcode'
import type { LocalInventory } from './localApi'

const uuid7 = '[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}'
const canonicalId = new RegExp('^' + uuid7 + '$')
const canonicalCode = new RegExp('^boxtrack:v1:' + uuid7 + ':(container|location):' + uuid7 + '$')
export function isLabelCode(code: string) {
  // JS $ also matches before a trailing newline; disallow all whitespace.
  return code.length <= 100 && !/\s/.test(code) && canonicalCode.test(code)
}

export function labelCode(kind: LocalInventory['LabelResolution']['kind'], record: Pick<LocalInventory['Container'], 'groupId' | 'id'>): string {
  if (!canonicalId.test(record.groupId) || !canonicalId.test(record.id) ||
      record.groupId.length !== 36 || record.id.length !== 36) throw new Error('Invalid resource identity')
  const code = `boxtrack:v1:${record.groupId}:${kind}:${record.id}`
  if (!isLabelCode(code)) throw new Error('Invalid label type')
  return code
}

/** Encode the actual payload using node-qrcode. Render numeric SVG paths
 * with a four-module quiet zone, square modules and no remote image service.
 */
export function qrGeometry(code: string) {
  if (!isLabelCode(code)) throw new Error('Invalid BoxTrack label')
  const { modules } = create(code, { errorCorrectionLevel: 'M' })
  const path: string[] = []
  for (let row = 0; row < modules.size; row++) {
    for (let col = 0; col < modules.size; col++) {
      if (modules.get(row, col)) path.push(`M${col + 4} ${row + 4}h1v1h-1z`)
    }
  }
  return { size: modules.size + 8, path: path.join('') }
}
