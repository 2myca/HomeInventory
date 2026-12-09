import { chromium } from 'playwright'
import { mkdir } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'

const base = new URL(process.env.BOXTRACK_VISUAL_URL || 'https://127.0.0.1:58443')
if (!['127.0.0.1', 'localhost', '[::1]'].includes(base.hostname)) {
  throw new Error('Use only a disposable local BoxTrack dev fixture.')
}
const username = process.env.BOXTRACK_VISUAL_USERNAME || 'owner'
const password = process.env.BOXTRACK_VISUAL_PASSWORD
if (!password) throw new Error('Set BOXTRACK_VISUAL_PASSWORD to the disposable fixture password.')
const output = fileURLToPath(new URL('../../docs/design/screenshots/', import.meta.url))
await mkdir(output, { recursive: true })

const browser = await chromium.launch()
try {
  for (const [name, width, height] of [['desktop', 1440, 900], ['mobile', 390, 844]]) {
    const context = await browser.newContext({
      viewport: { width, height }, deviceScaleFactor: 1,
      ignoreHTTPSErrors: true,
    })
    try {
      const page = await context.newPage()
      await page.goto(base.href)
      await page.getByLabel('Username', { exact: true }).fill(username)
      await page.getByLabel('Password', { exact: true }).fill(password)
      await page.getByRole('button', { name: 'Sign in', exact: true }).click()
      await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Find', exact: true }).click()
      const dashboard = page.getByRole('region', { name: 'Find dashboard' })
      await dashboard.waitFor({ state: 'visible' })
      await page.getByText('Loading recent activity…', { exact: true }).waitFor({ state: 'hidden' })
      await page.getByText('Loading packing status…', { exact: true }).waitFor({ state: 'hidden' })
      if (await dashboard.getByRole('alert').count()) throw new Error('Fixture dashboard reported a loading error.')
      await page.evaluate(async () => {
        await document.fonts.ready
        await Promise.all(Array.from(document.images, image => image.decode().catch(() => undefined)))
      })
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
      if (overflow) throw new Error(name + ': page overflows horizontally')
      await page.screenshot({ path: join(output, 'find-' + name + '.png'), animations: 'disabled', fullPage: false })
      if (name === 'mobile') await page.screenshot({ path: join(output, 'find-mobile-full.png'), animations: 'disabled', fullPage: true })
      console.log('Captured ' + name + ' ' + width + '×' + height)
    } finally {
      await context.close()
    }
  }
} finally {
  await browser.close()
}
