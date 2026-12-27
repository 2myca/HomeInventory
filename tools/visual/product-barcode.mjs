// Regression check for #234: the built app, served by the real runtime with its
// real Content-Security-Policy, must load its WebAssembly decoder and read
// product barcodes. Synthetic symbols only; nothing is written to inventory.
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { eanModules } from '../../apps/web/src/test/eanSymbol.mjs'

const base = new URL(process.env.BOXTRACK_VISUAL_URL || 'https://127.0.0.1:58443')
if (!['127.0.0.1', 'localhost', '[::1]'].includes(base.hostname)) {
  throw new Error('Use only a disposable local BoxTrack dev fixture.')
}
const password = process.env.BOXTRACK_VISUAL_PASSWORD
if (!password) throw new Error('Set BOXTRACK_VISUAL_PASSWORD to the disposable fixture password.')
const symbols = [['UPC-A', '036000291452'], ['EAN-13', '5901234123457']]

const browser = await chromium.launch()
try {
  // The CSP stays enforced: no bypassCSP. The certificate is the fixture's own.
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, ignoreHTTPSErrors: true })
  await context.addInitScript(() => {
    // Safari and Firefox have no BarcodeDetector. Remove it so a pass can only
    // come from the WebAssembly decoder.
    delete globalThis.BarcodeDetector
    globalThis.cspViolations = []
    document.addEventListener('securitypolicyviolation', event => globalThis.cspViolations.push({
      directive: event.effectiveDirective, blocked: event.blockedURI, policy: event.originalPolicy,
    }))
  })
  const page = await context.newPage()
  const messages = []
  page.on('console', message => messages.push(message.type() + ': ' + message.text()))
  const response = await page.goto(base.href)
  console.log('Served Content-Security-Policy: ' + response.headers()['content-security-policy'])

  // Import the emitted decoder chunk exactly as the scanner does.
  const loaded = await page.evaluate(async () => {
    const entry = document.querySelector('script[type="module"][src]').src
    const chunk = (await (await fetch(entry)).text()).match(/softwareBarcodeBrowser-[\w-]+\.js/)?.[0]
    if (!chunk) throw new Error('The build does not reference the software decoder chunk')
    const { loadSoftwareBarcode } = await import(new URL(chunk, entry).href)
    try {
      globalThis.decodeSoftwareBarcode = await loadSoftwareBarcode()
      return null
    } catch (cause) { return String(cause) }
  })
  if (loaded !== null) {
    await page.waitForTimeout(250) // Violation events are delivered as later tasks.
    throw new Error(['loadSoftwareBarcode() failed under the served CSP.', 'Reason: ' + loaded,
      'CSP violations: ' + JSON.stringify(await page.evaluate(() => globalThis.cspViolations), null, 2),
      'Console:', ...messages].join('\n'))
  }
  console.log('PASS: loadSoftwareBarcode() compiled the WebAssembly decoder under the served CSP')

  for (const [name, code] of symbols) {
    const decoded = await page.evaluate(async modules => {
      const scale = 3, quiet = 12, canvas = document.createElement('canvas')
      canvas.width = (modules.length + 2 * quiet) * scale
      canvas.height = 160
      const context = canvas.getContext('2d')
      context.fillStyle = '#fff'
      context.fillRect(0, 0, canvas.width, canvas.height)
      context.fillStyle = '#000'
      for (const [index, bit] of [...modules].entries()) if (bit === '1') context.fillRect((quiet + index) * scale, 20, scale, 120)
      return globalThis.decodeSoftwareBarcode(context.getImageData(0, 0, canvas.width, canvas.height))
    }, eanModules(code))
    assert.equal(decoded, code, name)
    console.log('PASS: decoded synthetic ' + name + ' ' + code + ' under the served CSP')
  }
  await context.close()
} finally {
  await browser.close()
}
