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

// CI only: open existing synthetic records through the real app. This creates
// genuine recent-view history and an empty active packing session, not stock.
async function exerciseFixture(page) {
  const response = await page.request.get(new URL('/api/local-auth/v1/session', base).href)
  if (!response.ok()) throw new Error('Fixture session unavailable: HTTP ' + response.status())
  const { groupId } = await response.json()
  const api = '/api/boxtrack/v1/groups/' + groupId
  async function records(path) {
    const result = await page.request.get(new URL(api + path, base).href)
    if (!result.ok()) throw new Error('Fixture read failed: ' + path)
    return (await result.json()).data
  }
  const navigation = page.getByRole('navigation', { name: 'Main navigation' })
  const recent = (id) => page.waitForResponse(response =>
    response.url().endsWith('/recent-views') &&
    response.request().method() === 'POST' &&
    response.ok() &&
    response.request().postDataJSON().resourceId === id
  )
  const locations = (await records('/locations')).slice(0, 3)
  const items = (await records('/catalogue-items')).slice(0, 3)
  const boxes = (await records('/containers')).slice(0, 3)
  if (!locations.length || !items.length || !boxes.length) throw new Error('Expected populated CI fixture')
  await navigation.getByRole('button', { name: 'Locations', exact: true }).click()
  for (const location of locations) {
    const row = page.locator('.local-location-tree li').filter({ has: page.getByText(location.name, { exact: true }) })
    await Promise.all([recent(location.id), row.getByRole('button', { name: 'Details', exact: true }).click()])
  }
  for (const item of items) {
    await navigation.getByRole('button', { name: 'Items', exact: true }).click()
    await Promise.all([recent(item.id), page.getByRole('button', { name: item.name, exact: true }).click()])
  }
  for (const box of boxes) {
    await Promise.all([recent(box.id), page.goto(new URL('/#/groups/' + groupId + '/boxes/' + box.id, base).href)])
  }
  const packing = page.waitForResponse(response => response.url().endsWith('/packing-continuation') && response.request().method() === 'POST' && response.ok())
  await Promise.all([packing, page.getByRole('button', { name: 'Add items to box', exact: true }).click()])
  // Reload Find, keeping the persisted packing session and actual recent views.
  await page.goto(new URL('/?visual=1#/find', base).href)
}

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
      await page.getByRole('navigation', { name: 'Main navigation' }).waitFor({ state: 'visible' })
      if (name === 'desktop' && process.env.BOXTRACK_VISUAL_EXERCISE_FIXTURE === '1') await exerciseFixture(page)
      await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Find', exact: true }).click()
      const dashboard = page.getByRole('region', { name: 'Find dashboard' })
      await dashboard.waitFor({ state: 'visible' })
      await page.getByText('Loading recent activity…', { exact: true }).waitFor({ state: 'hidden' })
      await page.getByText('Loading packing status…', { exact: true }).waitFor({ state: 'hidden' })
      if (await dashboard.getByRole('alert').count()) throw new Error('Fixture dashboard reported a loading error.')
      await page.evaluate(async () => {
        await document.fonts.ready
        if (!document.fonts.check('600 16px Inter') || ![...document.fonts].some(font => font.family === 'Inter' && font.status === 'loaded')) throw new Error('Self-hosted Inter failed to load')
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
