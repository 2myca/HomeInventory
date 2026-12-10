// Disposable runner: real candidate bundle, real cookie auth and TLS.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
if (process.env.GITHUB_ACTIONS !== 'true' || process.env.CI !== 'true') throw new Error('Disposable CI only')
const origin = 'https://127.0.0.1:58443'
const browser = await chromium.launch()
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()
  const inventory = []
  page.on('request', request => {
    if (request.url().includes('/api/boxtrack/')) inventory.push(request.url())
  })
  await page.goto(origin)
  await page.getByText('SYNTHETIC MEASURED PREVIEW', { exact: true }).waitFor()
  await page.getByLabel('Username', { exact: true }).fill('owner')
  await page.getByLabel('Password', { exact: true }).fill('CI synthetic measured password 123')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.getByRole('navigation', { name: 'Main navigation' }).waitFor()
  await page.locator('#modern-search').fill('Test flour')
  await page.getByRole('button', { name: 'Search inventory', exact: true }).click()
  const results = page.getByRole('region', { name: 'Item results' })
  await results.getByText('250 g', { exact: true }).waitFor()
  assert(inventory.length && inventory.every(url => url.includes('/api/boxtrack/v2/')))
  const group = '018f0000-0000-7000-8000-000000000200'
  await page.goto(origin + '/#/groups/' + group + '/production/recipes')
  await page.getByRole('button', { name: 'CI bread', exact: true }).click()
  await page.getByText('750.000001 g', { exact: true }).waitFor()
  await page.getByText('125.5 mL', { exact: true }).waitFor()
  await page.getByText('× 2', { exact: true }).waitFor()
  assert(inventory.every(url => url.includes('/api/boxtrack/v2/')))
  await context.close()
  console.log('Verified authenticated measured search, route and recipe amounts in Chromium.')
} finally {
  await browser.close()
}
