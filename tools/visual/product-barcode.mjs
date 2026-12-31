// Regression check for #234: the built app, served by the real runtime with its
// real Content-Security-Policy, must load its WebAssembly decoder and read
// product barcodes. Synthetic symbols only; nothing is written to inventory.
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { mkdir } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { ean8Modules, eanModules } from '../../apps/web/src/test/eanSymbol.mjs'
import { checkUpdatePrompt } from './update-prompt.mjs'

const base = new URL(process.env.BOXTRACK_VISUAL_URL || 'https://127.0.0.1:58443')
if (!['127.0.0.1', 'localhost', '[::1]'].includes(base.hostname)) {
  throw new Error('Use only a disposable local BoxTrack dev fixture.')
}
const password = process.env.BOXTRACK_VISUAL_PASSWORD
if (!password) throw new Error('Set BOXTRACK_VISUAL_PASSWORD to the disposable fixture password.')
const output = fileURLToPath(new URL('../../docs/design/screenshots/', import.meta.url))
await mkdir(output, { recursive: true })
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
    // A synthetic 720p camera. It shows whatever symbol the check chooses.
    globalThis.cameraModules = ''
    globalThis.cameraSecondModules = ''
    globalThis.cameraModulePixels = 2.4
    globalThis.cameraPortrait = false
    globalThis.cameraHigh = false
    globalThis.cameraScreenshotDelay = false
    const setTimer = window.setTimeout.bind(window)
    window.setTimeout = (callback, delay, ...args) =>
      setTimer(callback, globalThis.cameraScreenshotDelay && delay === 150 ? 400 : delay, ...args)
    globalThis.cameraFallbacks = 0
    globalThis.decodeTimings = []
    new PerformanceObserver(list => {
      for (const entry of list.getEntries()) if (entry.name === 'comb-scanner-decode')
        globalThis.decodeTimings.push({ ...entry.detail, ms: entry.duration })
    }).observe({ type: 'measure' })
    globalThis.cameraBlocked = false
    globalThis.cameraStarts = 0
    globalThis.cameraStops = 0
    navigator.mediaDevices.getUserMedia = async constraints => {
      if (globalThis.cameraBlocked) throw new DOMException('Synthetic permission denial', 'NotAllowedError')
      globalThis.cameraStarts++
      const canvas = document.createElement('canvas')
      // Keep the same 720p pixels in either orientation.
      if (constraints.video.width.ideal !== 1920 || constraints.video.height.ideal !== 1080) throw new Error('Expected 1080p ideal')
      const long = globalThis.cameraHigh ? 1920 : 1280, short = globalThis.cameraHigh ? 1080 : 720
      canvas.width = globalThis.cameraPortrait ? short : long
      canvas.height = globalThis.cameraPortrait ? long : short
      const context = canvas.getContext('2d')
      const draw = () => {
        context.fillStyle = '#d2d2d2'
        context.fillRect(0, 0, canvas.width, canvas.height)
        context.fillStyle = '#282828'
        // At 2.4 px per module (18% of the frame) a barcode is large enough only in the
        // full-resolution centre crop. The 960 px overview sees it at 1.8 px and refuses it.
        const module = globalThis.cameraModulePixels
        const drawSymbol = (modules, top) => {
          const left = (canvas.width - modules.length * module) / 2
          for (const [index, bit] of [...modules].entries()) if (bit === '1') context.fillRect(left + index * module, top, module, 80)
        }
        const middle = canvas.height / 2 - 40
        drawSymbol(globalThis.cameraModules, globalThis.cameraSecondModules ? middle - 150 : middle)
        drawSymbol(globalThis.cameraSecondModules, middle + 150)
      }
      draw()
      const timer = setInterval(draw, 50)
      const stream = canvas.captureStream(20)
      const [track] = stream.getTracks(), stop = track.stop.bind(track)
      // Keep the requested size during the benchmark to measure both sizes
      // independently, even if the scanner requests a downgrade.
      track.applyConstraints = async constraints => {
        if (constraints.width.ideal === 1280 && constraints.height.ideal === 720) globalThis.cameraFallbacks++
        throw new Error('Synthetic fixed-size camera')
      }
      track.stop = () => { if (track.readyState === 'live') globalThis.cameraStops++; clearInterval(timer); stop() }
      return stream
    }
  })
  const page = await context.newPage()
  const messages = []
  page.on('console', message => messages.push(message.type() + ': ' + message.text()))
  const decoderResponses = []
  page.on('response', reply => { if (new URL(reply.url()).pathname.endsWith('.wasm')) decoderResponses.push(reply) })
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

  // The decoder falls back to a slower path when the type is wrong, so loading
  // alone would not reveal a bad Content-Type.
  assert.ok(decoderResponses.length > 0, 'The page did not request a .wasm file')
  for (const reply of decoderResponses) {
    const { origin, pathname } = new URL(reply.url())
    assert.deepEqual({ origin, status: reply.status(), type: reply.headers()['content-type'] },
      { origin: base.origin, status: 200, type: 'application/wasm' }, pathname)
    console.log('PASS: ' + pathname + ' is same-origin, 200 and application/wasm')
  }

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
  assert.deepEqual(await page.evaluate(() => globalThis.cspViolations), [], 'The decoder must not trigger any CSP violation')

  // The policy change permits WebAssembly only. Run these from a page task,
  // because DevTools evaluation itself may be exempt from the page's CSP.
  const blocked = await page.evaluate(() => new Promise(resolve => setTimeout(() => {
    const attempt = run => { try { run(); return 'allowed' } catch (cause) { return cause.name } }
    const results = { eval: attempt(() => (0, eval)('1')), Function: attempt(() => new Function('return 1')()) }
    const inline = document.createElement('script')
    inline.textContent = 'globalThis.inlineScriptRan = true'
    document.body.append(inline)
    const remote = document.createElement('script')
    remote.src = 'data:text/javascript,globalThis.remoteScriptRan=true'
    remote.onload = remote.onerror = () => setTimeout(() => resolve({ ...results,
      inline: globalThis.inlineScriptRan ? 'allowed' : 'blocked', foreign: globalThis.remoteScriptRan ? 'allowed' : 'blocked',
      violations: globalThis.cspViolations.map(row => row.directive + ' ' + row.blocked),
    }), 250)
    document.body.append(remote)
  })))
  assert.deepEqual({ ...blocked, violations: undefined },
    { eval: 'EvalError', Function: 'EvalError', inline: 'blocked', foreign: 'blocked', violations: undefined })
  console.log('PASS: eval, Function, inline and non-self scripts are still blocked: ' + blocked.violations.join('; '))

  // The owner's report, end to end: sign in, press Scan, show a product barcode.
  await page.goto(base.href)
  await page.getByLabel('Username', { exact: true }).fill(process.env.BOXTRACK_VISUAL_USERNAME || 'owner')
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  const navigation = page.getByRole('navigation', { name: 'Main navigation' })
  await navigation.waitFor({ state: 'visible' })
  const scan = page.getByRole('button', { name: 'Scan label or barcode', exact: true })
  const navScan = navigation.getByRole('button', { name: 'Scan', exact: true })
  const dialog = page.getByRole('dialog', { name: 'Scan label or barcode' })
  const close = dialog.getByRole('button', { name: 'Close dialog' })
  const camera = dialog.getByRole('button', { name: 'Stop camera' })
  const manual = dialog.getByLabel('Paste or scan a label or barcode', { exact: true })
  const typeCode = dialog.getByRole('button', { name: 'Type a code instead' })
  const useCamera = dialog.getByRole('button', { name: 'Use camera', exact: true })
  const guide = page.locator('.scanner-brackets')
  const focused = locator => locator.evaluate(el => document.activeElement === el)
  await navigation.getByRole('button', { name: 'Find', exact: true }).click()
  // Never ask real providers from a synthetic screenshot.
  await page.route('**/barcodes/*/lookup', route => {
    const code = new URL(route.request().url()).pathname.split('/').at(-2)
    return route.fulfill({ json: { data: {
      code: code.length === 12 ? '0' + code : code, source: 'openfoodfacts', cached: false,
      household: { types: [], typeCount: 0, stock: [], stockCount: 0 }, global: [],
      suggestion: { name: 'Sample oats', brand: 'Sample pantry', quantity: '400 g' },
      attribution: { text: 'Open Food Facts', url: 'https://world.openfoodfacts.org/product/' + code, licenseUrl: 'https://opendatacommons.org/licenses/odbl/' },
      attempts: [{ provider: 'openfoodfacts', outcome: 'hit' }],
    }, meta: { requestId: 'synthetic' } } })
  })
  // Batch 3: use the same served scanner, synthetic camera and permission denial
  // at both breakpoints. No lookup or stock write is needed for these captures.
  for (const [name, viewport] of [['desktop', { width: 1280, height: 900 }], ['mobile', { width: 390, height: 844 }]]) {
    await page.setViewportSize(viewport)
    const opener = name === 'desktop' ? scan : navScan
    await opener.click()
    await guide.waitFor({ state: 'visible' })
    await dialog.getByText('Aim at a barcode or Comb label.', { exact: true }).waitFor({ state: 'visible' })
    await page.evaluate(() => document.fonts.ready)
    await page.screenshot({ path: join(output, 'scanner-copy-camera-' + name + '.png'), animations: 'disabled' })
    if (name === 'desktop') await camera.click()
    else await typeCode.click()
    await manual.waitFor({ state: 'visible' })
    await manual.fill('000999')
    await page.screenshot({ path: join(output, 'scanner-copy-manual-' + name + '.png'), animations: 'disabled' })
    await close.click()

    await page.evaluate(() => { globalThis.cameraBlocked = true })
    await opener.click()
    await dialog.getByText("Couldn't use camera. Check permissions or enter a label code or barcode.", { exact: true }).waitFor({ state: 'visible' })
    await page.screenshot({ path: join(output, 'scanner-copy-blocked-' + name + '.png'), animations: 'disabled' })
    if (name === 'mobile') await typeCode.click()
    await manual.waitFor({ state: 'visible' })
    await close.click()
    await page.evaluate(() => { globalThis.cameraBlocked = false })
  }
  console.log('PASS: camera, manual entry and denied camera copy on desktop and phone')

  // Measure actual capture + jsQR + WASM passes on the production scanner.
  const cdp = await context.newCDPSession(page)
  for (const [profile, rate] of [['desktop', 1], ['slow-phone', 4]]) {
    await cdp.send('Emulation.setCPUThrottlingRate', { rate })
    await page.setViewportSize(profile === 'desktop' ? { width: 1280, height: 900 } : { width: 390, height: 844 })
    for (const high of [false, true]) {
      await page.evaluate(high => { globalThis.cameraHigh = high; globalThis.decodeTimings = []; globalThis.cameraFallbacks = 0 }, high)
      await (profile === 'desktop' ? scan : navScan).click()
      await guide.waitFor({ state: 'visible' })
      let samples = []
      for (let attempt = 0; attempt < 120 && samples.length < 12; attempt++) {
        await page.waitForTimeout(250)
        samples = await page.evaluate(() => globalThis.decodeTimings)
      }
      assert.ok(samples.length >= 12, 'Expected at least 12 complete frame measurements')
      const values = samples.slice(0, 12).map(row => row.ms).sort((a,b) => a-b)
      const fallbacks = await page.evaluate(() => globalThis.cameraFallbacks)
      console.log('DECODE #276 ' + profile + ' ' + (high ? '1080p' : '720p') + ' n=12 median=' + values[6].toFixed(1) + 'ms max=' + values.at(-1).toFixed(1) + 'ms fallbackRequests=' + fallbacks)
      if (high && samples.some(row => row.ms > 150)) assert.equal(fallbacks, 1, 'Over-budget 1080p must request 720p once')
      await close.click()
    }
  }
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: 1 })
  await cdp.detach()
  await page.evaluate(() => { globalThis.cameraHigh = false })
  await page.setViewportSize({ width: 1280, height: 900 })
  await scan.click()
  await guide.waitFor({ state: 'visible' })
  assert.ok(await focused(close), 'Desktop scanner should focus Close when opened')
  assert.ok(await manual.isVisible(), 'Desktop manual input remains visible')
  assert.ok(!(await typeCode.isVisible()), 'Desktop should not show the mode toggle')
  assert.ok((await dialog.boundingBox()).width < 1280, 'Desktop dialog must not be full screen')
  assert.equal(await dialog.locator('video').evaluate(el => getComputedStyle(el).objectFit), 'contain')
  assert.ok((await manual.boundingBox()).y < (await dialog.locator('video').boundingBox()).y)
  await close.click()
  assert.ok(await focused(scan), 'Desktop scanner should restore focus')
  await page.evaluate(() => { globalThis.cameraScreenshotDelay = true })
  await scan.click()
  await guide.waitFor({ state: 'visible' })
  await page.evaluate(modules => { globalThis.cameraModulePixels = 2.4; globalThis.cameraModules = modules }, eanModules(symbols[0][1]))
  await page.locator('.scanner-overlay[data-state="pending"] .scanner-outline-colour').waitFor({ state: 'visible' })
  await page.screenshot({ path: join(output, 'scanner-pending-desktop.png') })
  await page.waitForURL(url => url.hash.includes(symbols[0][1]))
  await page.evaluate(() => { globalThis.cameraModules = ''; globalThis.cameraScreenshotDelay = false })
  const card = page.locator('.barcode-suggestion')
  // Use a known synthetic unmatched barcode for the card, independent of fixture stock.
  await page.locator('#modern-search').fill('000999')
  await page.locator('#modern-search').press('Enter')
  await card.waitFor({ state: 'visible' })
  assert.equal(await card.getByRole('button', { name: 'Create item type: Sample oats' }).textContent(), 'Create')
  assert.ok(await card.getByText('Suggested item type', { exact: true }).isVisible())
  await page.screenshot({ path: join(output, 'scanner-find-suggestion-desktop.png') })
  await card.getByRole('button', { name: 'Create item type' }).click()
  assert.equal(await page.locator('#pack-create-name').inputValue(), 'Sample oats · Sample pantry · 400 g')
  await page.getByRole('button', { name: 'Cancel creation' }).click()
  await page.setViewportSize({ width: 390, height: 844 })
  await navScan.click()
  await typeCode.click()
  await manual.fill('000998')
  await dialog.getByRole('button', { name: 'Find' }).click()
  await card.waitFor({ state: 'visible' })
  assert.equal(await card.getByRole('button', { name: 'Create item type: Sample oats' }).textContent(), 'Create')
  assert.ok(await card.getByText('Suggested item type', { exact: true }).isVisible())
  await page.screenshot({ path: join(output, 'scanner-find-suggestion-mobile.png') })
  await navigation.getByRole('button', { name: 'Find', exact: true }).click()
  await page.setViewportSize({ width: 390, height: 844 })

  // The phone dialog takes the entire viewport, but the header never scrolls
  // with its contents. Test the navigation opener, not just the search icon.
  await navScan.click()
  await guide.waitFor({ state: 'visible' })
  assert.ok(await focused(close), 'Phone scanner should focus Close when opened')
  assert.deepEqual(await dialog.boundingBox(), { x: 0, y: 0, width: 390, height: 844 })
  assert.equal(await dialog.locator('.local-modal-content').evaluate(el => getComputedStyle(el).overflowY), 'auto')
  const preview = dialog.locator('video')
  const hint = dialog.getByText('Aim at a barcode or Comb label.', { exact: false })
  const videoBox = await preview.boundingBox()
  assert.ok(Math.abs(videoBox.height - 844 * .6) < 1, 'Phone video height should be 60vh')
  assert.equal(await preview.evaluate(el => getComputedStyle(el).objectFit), 'cover')
  assert.ok(videoBox.y + videoBox.height <= (await hint.boundingBox()).y, 'Preview should be above the hint')
  assert.ok((await hint.boundingBox()).y < (await typeCode.boundingBox()).y, 'Manual link should follow the camera')
  assert.ok(!(await manual.isVisible()), 'Phone manual input starts collapsed')
  // DOM order and actual browser keyboard navigation must follow the phone layout.
  const scannerOrder = await dialog.locator('.local-camera-scanner').evaluate(el =>
    Array.from(el.children).map(child => child.matches('.scanner-preview') ? 'preview'
      : child.matches('[role="status"]') ? 'status' : child.tagName.toLowerCase()))
  assert.deepEqual(scannerOrder, ['preview', 'p', 'status', 'button'], 'Camera status must precede Stop in the DOM')
  await page.keyboard.press('Tab')
  assert.ok(await focused(camera), 'Tab from Close should focus Stop camera')
  await page.keyboard.press('Tab')
  assert.ok(await focused(typeCode), 'Tab from Stop camera should focus Type a code instead')
  // The guide must map the same 60% x 35% centre crop under cover, including
  // when its edges extend beyond the visible portrait preview.
  const rect = await dialog.locator('.scanner-overlay > g > svg').evaluate(el =>
    ['x', 'y', 'width', 'height'].map(key => Number(el.getAttribute(key))))
  const scale = Math.max(videoBox.width / 1280, videoBox.height / 720)
  const expected = [(videoBox.width - 1280 * scale) / 2 + 256 * scale,
    (videoBox.height - 720 * scale) / 2 + 234 * scale, 768 * scale, 252 * scale]
  rect.forEach((value, index) => assert.ok(Math.abs(value - expected[index]) < 1, 'Cover guide rect must match centre crop'))
  const starts = await page.evaluate(() => globalThis.cameraStarts)
  const stops = await page.evaluate(() => globalThis.cameraStops)
  await typeCode.click()
  await manual.waitFor({ state: 'visible' })
  assert.ok(await focused(manual), 'Manual entry should focus the input')
  assert.equal(await dialog.locator('video').count(), 0, 'Manual entry should remove the camera preview')
  assert.equal(await page.evaluate(() => globalThis.cameraStops), stops + 1, 'Manual entry should release the track')
  await page.evaluate(() => document.fonts.ready)
  await page.screenshot({ path: join(output, 'scanner-manual-mobile.png') })
  await useCamera.click()
  await guide.waitFor({ state: 'visible' })
  assert.ok(!(await manual.isVisible()), 'Use camera should collapse the manual form again')
  assert.equal(await page.evaluate(() => globalThis.cameraStarts), starts + 1, 'Use camera should acquire a new track')
  assert.ok(await focused(camera), 'Use camera should return focus to the camera action')
  await close.click()
  assert.ok(await focused(navScan), 'Phone scanner should restore focus to the nav Scan button')
  // The landscape source above checks clipped cover geometry. Use a portrait
  // camera for the phone screenshots, showing all four actual crop corners.
  await page.evaluate(() => { globalThis.cameraPortrait = true })
  const amberOutlines = page.locator('.scanner-overlay[data-state="ambiguous"] .scanner-outline-colour')
  for (const [name, code] of symbols) {
    await navigation.getByRole('button', { name: 'Find', exact: true }).click()
    await navScan.click()
    await page.getByText('Aim at a barcode or Comb label.', { exact: false }).waitFor({ state: 'visible' })
    if (name === 'UPC-A') {
      await guide.waitFor({ state: 'visible' })
      await page.evaluate(() => document.fonts.ready)
      await page.screenshot({ path: join(output, 'scanner-guide-mobile.png') })
      await page.evaluate(([first, second]) => {
        globalThis.cameraModules = first
        globalThis.cameraSecondModules = second
        globalThis.cameraModulePixels = 4
      }, symbols.map(([, value]) => eanModules(value)))
      await page.getByText('Two barcodes. Aim at one.', { exact: true }).waitFor({ state: 'visible' })
      assert.equal(await amberOutlines.count(), 2, 'Expected both ambiguous outlines')
      await page.screenshot({ path: join(output, 'scanner-two-codes-mobile.png') })
      await page.evaluate(() => { globalThis.cameraModules = ''; globalThis.cameraSecondModules = '' })
      await page.getByText('Two barcodes. Aim at one.', { exact: true }).waitFor({ state: 'hidden' })
    }
    // Too far away first: refused with a hint. Then closer: accepted.
    await page.evaluate(modules => { globalThis.cameraModulePixels = 1.8; globalThis.cameraModules = modules }, eanModules(code))
    await page.getByText('Move closer', { exact: true }).waitFor({ state: 'visible' })
    await page.waitForTimeout(1000) // Several more frames: it must stay refused.
    assert.ok(!new URL(page.url()).hash.includes(code), 'The camera accepted a barcode that is too small')
    if (name === 'UPC-A') {
      // The accepted hold is 600 ms. Observe the DOM mutation
      // before resizing the synthetic symbol. Avoid waitForFunction, whose
      // string evaluation is correctly blocked by the served CSP.
      try {
        await page.evaluate(() => { globalThis.cameraScreenshotDelay = true; globalThis.cameraModulePixels = 2.4 })
        await page.locator('.scanner-overlay[data-state="pending"] .scanner-outline-colour').waitFor({ state: 'visible' })
        await page.screenshot({ path: join(output, 'scanner-pending-mobile.png') })
        await page.evaluate(() => { globalThis.cameraScreenshotDelay = false })
        await page.evaluate(() => new Promise((resolve, reject) => {
          const selector = '.scanner-overlay[data-state="accepted"] .scanner-outline-colour'
          if (document.querySelector(selector)) { resolve(); return }
          const observer = new MutationObserver(() => {
            if (document.querySelector(selector)) {
              clearTimeout(timeout)
              observer.disconnect()
              resolve()
            }
          })
          const timeout = setTimeout(() => {
            observer.disconnect()
            reject(new Error('No accepted outline within 15 seconds'))
          }, 15000)
          observer.observe(document.body, { subtree: true, childList: true, attributes: true })
          globalThis.cameraModulePixels = 2.4
        }))
        await page.screenshot({ path: join(output, 'scanner-found-mobile.png') })
      } catch (cause) {
        throw new Error('Did not capture the real accepted outline. URL: ' + page.url() +
          '; scanner: ' + await dialog.textContent({ timeout: 1000 }).catch(() => '(closed)'), { cause })
      }
    } else await page.evaluate(() => { globalThis.cameraModulePixels = 2.4 })
    await page.waitForURL(url => url.hash.includes(code))
    await page.evaluate(() => { globalThis.cameraModules = '' })
    console.log('PASS: asked to move closer to a small synthetic ' + name + ', then scanned it and looked up ' + code)
  }
  // A genuine short code is recognized but refused, because part of a tilted
  // EAN-13 can look the same. Typing it still works.
  const short = '96385074'
  await navigation.getByRole('button', { name: 'Find', exact: true }).click()
  await navScan.click()
  await page.getByText('Aim at a barcode or Comb label.', { exact: false }).waitFor({ state: 'visible' })
  await page.evaluate(modules => { globalThis.cameraModules = modules }, ean8Modules(short))
  await page.getByText('Barcode too short. Type it in instead.', { exact: true }).waitFor({ state: 'visible' })
  await page.waitForTimeout(1000) // Several more frames: it must stay refused.
  assert.ok(!new URL(page.url()).hash.includes(short), 'The camera accepted a short barcode')
  await typeCode.click()
  await manual.fill(short)
  await dialog.getByRole('button', { name: 'Find', exact: true }).click()
  await page.waitForURL(url => url.hash.includes(short))
  console.log('PASS: refused synthetic EAN-8 ' + short + ' from the camera with a hint, and accepted it typed')

  await checkUpdatePrompt(context, base, join(output, 'scanner-update-prompt-mobile.png'))

  const signedOut = await page.request.post(new URL('/api/local-auth/v1/logout', base).href, {
    data: {}, headers: { Origin: base.origin, 'X-CSRF': '1' },
  })
  assert.equal(signedOut.status(), 204)
  await context.close()
} finally {
  await browser.close()
}
