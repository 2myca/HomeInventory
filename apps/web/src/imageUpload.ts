export function validPhoto(file: File) {
  return ['image/jpeg', 'image/png'].includes(file.type) && file.size > 0 && file.size <= 1024 * 1024
}

export async function encodePhoto(file: File) {
  if (!validPhoto(file)) throw new Error('Choose a JPEG or PNG no larger than 1 MB.')
  const bytes = new Uint8Array(await file.arrayBuffer())
  let binary = ''
  for (let offset = 0; offset < bytes.length; offset += 8192) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 8192))
  }
  return btoa(binary)
}
