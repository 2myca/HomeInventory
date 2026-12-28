// Regression check for #248: a page from an older build asks for a file that the
// server no longer has. It must offer a reload, never reload by itself, and work
// after the reload. Called by product-barcode.mjs, which supplies a signed-in
// context with a synthetic camera. Nothing is written to inventory.
import assert from 'node:assert/strict'

export async function checkUpdatePrompt(context, base, screenshot) {
  const page = await context.newPage()
  await page.setViewportSize({ width: 390, height: 844 })
  // The scanner loads this chunk only when it is first opened. Routing it also
  // turns off the browser's HTTP cache for this page.
  const chunk = '**/assets/softwareBarcodeBrowser-*.js'
  let refused = 0
  await page.route(chunk, route => {
    refused++
    return route.fulfill({ status: 404, contentType: 'application/json', body: '{"code":"HTTP_ERROR"}' })
  })
  const warnings = []
  page.on('console', message => { if (message.type() === 'warning') warnings.push(message.text()) })
  const served = {}
  page.on('response', reply => {
    const { origin, pathname } = new URL(reply.url())
    if (origin === base.origin) served[pathname] = reply.headers()['cache-control']
  })
  let loads = 0
  page.on('load', () => { loads++ })

  await page.goto(base.href)
  const navigation = page.getByRole('navigation', { name: 'Main navigation' })
  await navigation.waitFor({ state: 'visible' })
  assert.equal(served['/'], 'no-store')
  const files = Object.entries(served).filter(([path]) => path.startsWith('/assets/'))
  assert.ok(files.some(([path]) => path.endsWith('.js')) && files.some(([path]) => path.endsWith('.css')))
  for (const [path, header] of files) assert.equal(header, 'public, max-age=31536000, immutable', path)
  console.log('PASS: the page is no-store and its ' + files.length + ' build files are immutable')

  const dialog = page.getByRole('dialog', { name: 'Scan QR or product barcode' })
  const toast = page.locator('.comb-toast').filter({ hasText: 'Comb was updated.' })
  const reload = toast.getByRole('button', { name: 'Reload', exact: true })
  async function scan() {
    await navigation.getByRole('button', { name: 'Find', exact: true }).click()
    await page.getByRole('button', { name: 'Scan QR to search', exact: true }).click()
    await dialog.locator('video').waitFor({ state: 'visible' })
  }
  const fallback = dialog.getByText('Product barcode camera decoding is not available in this browser.', { exact: false })

  await page.evaluate(() => { globalThis.sameDocument = true })
  assert.equal(await toast.count(), 0, 'Nothing has failed yet')
  await scan()
  await fallback.waitFor({ state: 'visible' })
  await dialog.getByRole('button', { name: 'Close dialog' }).click()
  await reload.waitFor({ state: 'visible' })
  await reload.click({ trial: true }) // Enabled and not covered, but not pressed.

  // A second failure adds neither a second prompt nor a second warning. By then
  // an ordinary toast would have expired, and an automatic reload would have run.
  await scan()
  await fallback.waitFor({ state: 'visible' })
  await dialog.getByRole('button', { name: 'Close dialog' }).click()
  await page.waitForTimeout(6000)
  assert.ok(refused > 0, 'The decoder chunk was not requested')
  assert.equal(await toast.count(), 1)
  assert.equal(warnings.filter(text => text.includes('barcode decoder failed to load')).length, 1, warnings.join('\n'))
  assert.equal(await page.evaluate(() => globalThis.sameDocument), true, 'The page reloaded by itself')
  assert.equal(loads, 1, 'The page reloaded by itself')
  await page.screenshot({ path: screenshot })
  console.log('PASS: a missing decoder chunk offers Reload once, stays, and does not reload by itself')

  // An open form holds the navigation lock, so the prompt must wait.
  await navigation.getByRole('button', { name: 'Pack', exact: true }).click()
  await page.getByRole('button', { name: '+ Add a box', exact: true }).click()
  const form = page.getByRole('dialog', { name: 'Add a box' })
  await form.waitFor({ state: 'visible' })
  await toast.waitFor({ state: 'detached' })
  await form.getByRole('button', { name: 'Close dialog' }).click()
  await reload.waitFor({ state: 'visible' })
  console.log('PASS: the prompt waits while a form is open and returns afterwards')

  await page.unroute(chunk)
  await Promise.all([page.waitForEvent('load'), reload.click()])
  await navigation.waitFor({ state: 'visible' })
  assert.equal(await page.evaluate(() => globalThis.sameDocument), undefined, 'Reload did not load a new page')
  assert.equal(await toast.count(), 0)
  await scan()
  await page.locator('.scanner-brackets').waitFor({ state: 'visible' })
  assert.deepEqual(await page.evaluate(() => globalThis.cspViolations), [], 'The prompt must not trigger any CSP violation')
  console.log('PASS: Reload loads the page again and the scanner guide is back')
  await page.close()

  // The chunk can still be in the browser's cache when the larger WebAssembly
  // file is not. That is the same problem and needs the same prompt.
  const second = await context.newPage()
  await second.route('**/assets/zxing_reader-*.wasm', route => route.fulfill({ status: 404, contentType: 'application/json', body: '{"code":"HTTP_ERROR"}' }))
  await second.goto(base.href)
  await second.getByRole('button', { name: 'Scan QR to search', exact: true }).click()
  await second.getByText('Product barcode camera decoding is not available in this browser.', { exact: false }).waitFor({ state: 'visible' })
  await second.getByRole('button', { name: 'Close dialog' }).click()
  await second.locator('.comb-toast').filter({ hasText: 'Comb was updated.' }).getByRole('button', { name: 'Reload', exact: true }).click({ trial: true })
  console.log('PASS: a missing WebAssembly file offers Reload too')
  await second.close()
}
