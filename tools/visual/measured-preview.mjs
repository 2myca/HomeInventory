// Disposable runner: real candidate bundle, real cookie auth and TLS.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'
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
  await results.getByText('· 250g', { exact: true }).waitFor()
  assert(inventory.length && inventory.every(url => url.includes('/api/boxtrack/v2/')))
  const group = '018f0000-0000-7000-8000-000000000200'
  await page.goto(origin + '/#/groups/' + group + '/production/recipes')
  await page.getByRole('button', { name: 'CI bread', exact: true }).click()
  await page.getByText('· 750.000001g', { exact: true }).waitFor()
  await page.getByText('· 125.5mL', { exact: true }).waitFor()
  await page.getByText('×2', { exact: true }).waitFor()
  assert(inventory.every(url => url.includes('/api/boxtrack/v2/')))
  // Continue from the known fixture created by the preceding real HTTP smoke.
  // Readbacks are ordinary authenticated GETs; every domain mutation below
  // originates from a visible UI action, not a test-only API write.
  const api = origin + '/api/boxtrack/v2/groups/' + group
  async function read(path) {
    // Playwright's Node HTTP client does not share Chromium's NSS trust.
    // Use browser-native HTTPS and its existing HttpOnly session, without
    // the app's API wrapper, TLS exceptions or copying cookie values.
    const result = await page.evaluate(async url => {
      if (new URL(url).origin !== window.location.origin) throw new Error('Unexpected readback origin')
      const response = await fetch(url, { method: 'GET', credentials: 'same-origin', cache: 'no-store', redirect: 'error' })
      return { status: response.status, data: response.ok ? (await response.json()).data : null }
    }, api + path)
    assert.equal(result.status, 200, 'read ' + path)
    return result.data
  }
  const catalogue = await read('/catalogue-items')
  const item = name => {
    const matches = catalogue.filter(row => row.name === name)
    assert.equal(matches.length, 1, 'unique synthetic item: ' + name)
    return matches[0]
  }
  const flour = item('Test flour'), milk = item('Test oat milk'), bread = item('Test bread')
  const stock = await read('/stock')
  const source = product => {
    const matches = stock.filter(row => row.match.item.id === product.id)
    assert.equal(matches.length, 1, 'unique initial source')
    return matches[0].details
  }
  const flourSource = source(flour), milkSource = source(milk)
  const pantry = (await read('/locations')).find(row => row.name === 'Test pantry')
  assert(pantry)
  const placement = async id => (await read('/placements/' + id)).placement
  const amount = (amount, unit) => ({ amount, unit })
  const post = path => page.waitForResponse(response =>
    response.url() === api + path && response.request().method() === 'POST')
  const mutations = []
  page.on('request', request => {
    if (request.url().startsWith(api) && request.method() === 'POST') {
      const path = request.url().slice(api.length)
      if (/production-events$|\/consume$|\/transfer$/.test(path)) mutations.push(path)
    }
  })
  async function choose(field, name) {
    const input = page.locator('#' + field)
    await input.click()
    const listId = await input.getAttribute('aria-controls')
    assert(listId)
    const option = page.locator('[id="' + listId + '"]').getByRole('option').filter({ has: page.getByText(name, { exact: true }) })
    await option.waitFor({ state: 'visible' })
    // Never click stale results from a pending search.
    await page.waitForFunction(id => document.getElementById(id)?.getAttribute('aria-busy') === 'false', listId)
    assert.equal(await option.count(), 1)
    await option.click()
  }

  await page.getByRole('button', { name: 'Record production using revision 1', exact: true }).click()
  await page.getByRole('button', { name: '+ Add input', exact: true }).click()
  await choose('source-1', 'Test flour')
  await page.locator('#input-count-1').fill('100.000001')
  await choose('source-3', 'Test oat milk')
  await page.locator('#input-count-3').fill('50.5')
  // 50.5 mL has an exact representation in litres. The stored basis stays mL.
  const volumeRow = page.locator('#input-count-3').locator('xpath=ancestor::div[contains(@class,"production-line")]')
  await volumeRow.getByRole('button', { name: 'L', exact: true }).click()
  assert.equal(await page.locator('#input-count-3').inputValue(), '0.0505')
  await choose('output-item-2', 'Test bread')
  await page.locator('#output-count-2').fill('1')
  await choose('destination-2', 'Test pantry')
  await page.getByRole('group', { name: 'Intended use' }).getByRole('button', { name: 'Household', exact: true }).click()
  await page.locator('#produced-2').fill('2026-12-10')
  await page.locator('#batch-2').fill('BROWSER-BREAD')
  await page.getByRole('button', { name: 'Review production', exact: true }).click()
  const review = page.locator('[aria-label="Review actual production"]')
  await review.waitFor({ state: 'visible' })
  assert.match(await review.innerText(), /149\.999999g/)
  assert.match(await review.innerText(), /324mL/)
  assert.equal(mutations.length, 0, 'review must not mutate stock')
  assert.deepEqual((await placement(flourSource.placementId)).quantity, amount('250.000000', 'g'))
  assert.deepEqual((await placement(milkSource.placementId)).quantity, amount('374.500000', 'mL'))
  const [production] = await Promise.all([post('/production-events'),
    review.getByRole('button', { name: 'Complete production', exact: true }).click()])
  assert.equal(production.status(), 201)
  const body = production.request().postDataJSON()
  assert.deepEqual(body.inputs, [
    { placementId: flourSource.placementId, version: flourSource.version, quantity: amount('100.000001', 'g') },
    { placementId: milkSource.placementId, version: milkSource.version, quantity: amount('50.500000', 'mL') },
  ])
  assert.equal(body.outputs[0].itemId, bread.id)
  assert.deepEqual(body.outputs[0].quantity, amount('1', 'count'))
  const { data: event } = await production.json()
  await page.getByRole('heading', { name: 'Completed production', exact: true }).waitFor()
  await page.getByText('Batch BROWSER-BREAD', { exact: false }).waitFor()
  assert.deepEqual(await read('/production-events/' + event.id), event)
  assert.deepEqual(await read('/stock-lots/' + event.outputs[0].lotId + '/producer'), event)
  assert.deepEqual((await placement(flourSource.placementId)).quantity, amount('149.999999', 'g'))
  assert.deepEqual((await placement(milkSource.placementId)).quantity, amount('324.000000', 'mL'))
  assert.deepEqual((await placement(event.outputs[0].placementId)).quantity, amount('1', 'count'))
  assert.deepEqual(mutations, ['/production-events'])
  console.log('Verified browser mixed production, exact source balances and immutable producer readback.')
  // Reopen the actual output's historical producer via the shareable URL.
  await page.goto(origin + '/#/groups/' + group + '/production/lots/' + event.outputs[0].lotId)
  await page.getByRole('heading', { name: 'Completed production', exact: true }).waitFor()
  await page.getByText('Batch BROWSER-BREAD', { exact: false }).waitFor()

  // Compact viewport: real fractional consumption through a direct stock
  // action route. Invalid overdraft must not invoke the mutation endpoint.
  await page.setViewportSize({ width: 390, height: 844 })
  const stockPath = '/#/groups/' + group + '/items/' + flour.id + '/stock/' + flourSource.placementId
  await page.goto(origin + stockPath + '/consume')
  const consume = page.locator('form[aria-label="Consume stock"]')
  await consume.waitFor({ state: 'visible' })
  await consume.locator('#consume-quantity').fill('150')
  assert.equal(await consume.getByRole('button', { name: 'Confirm consumption' }).isDisabled(), true)
  assert.equal(mutations.length, 1)
  await consume.locator('#consume-quantity').fill('0.000001')
  await consume.getByText('149.999998g', { exact: true }).waitFor()
  const consumePath = '/placements/' + flourSource.placementId + '/consume'
  const [consumed] = await Promise.all([post(consumePath),
    consume.getByRole('button', { name: 'Confirm consumption', exact: true }).click()])
  assert.equal(consumed.status(), 200)
  assert.deepEqual(consumed.request().postDataJSON(), { quantity: amount('0.000001', 'g') })
  await consume.waitFor({ state: 'hidden' })
  assert.deepEqual((await placement(flourSource.placementId)).quantity, amount('149.999998', 'g'))
  // Closing the form precedes the asynchronous stock reload. Navigation
  // remains deliberately locked until reloadConsume finishes; wait for
  // the rendered balance AND the enabled navigation, not an arbitrary delay.
  await page.locator('.item-title-quantity').filter({ hasText: '149.999998g recorded' }).waitFor()
  const findButton = page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Find', exact: true })
  await findButton.and(page.locator('button:not(:disabled)')).waitFor({ state: 'visible' })
  await page.waitForFunction(hash => window.location.hash === hash, stockPath.slice(1))
  console.log('Verified browser fractional consumption, persisted balance and completed UI refresh.')

  // Move a precise fraction without changing total stock. Read the returned
  // destination identity rather than guessing which row was created.
  const garage = (await read('/locations')).find(row => row.name === 'Garage')
  assert(garage)
  await page.goto(origin + stockPath + '/move')
  const movement = page.locator('section[aria-label="Move items"]')
  await movement.waitFor({ state: 'visible' })
  await movement.locator('#movement-quantity').fill('25.123456')
  // Loose stock defaults to a box destination. Deliberately choose a
  // different physical location using the existing destination toggle.
  const destinationType = movement.getByRole('group', { name: 'Destination type', exact: true })
  const physicalLocation = destinationType.getByRole('button', { name: 'Physical location (loose stock)', exact: true })
  await physicalLocation.click()
  assert.equal(await physicalLocation.getAttribute('aria-pressed'), 'true')
  await choose('movement-location', 'Garage')
  console.log('Verified browser movement destination selection.')
  await movement.getByText('Remaining at source: 124.876542g', { exact: true }).waitFor()
  const movePath = '/placements/' + flourSource.placementId + '/transfer'
  const [moved] = await Promise.all([post(movePath),
    movement.getByRole('button', { name: 'Move items', exact: true }).click()])
  assert.equal(moved.status(), 200)
  assert.deepEqual(moved.request().postDataJSON(), { quantity: amount('25.123456', 'g'), locationId: garage.id })
  const { data: transfer } = await moved.json()
  await movement.waitFor({ state: 'hidden' })
  assert.deepEqual((await placement(flourSource.placementId)).quantity, amount('124.876542', 'g'))
  const destination = await placement(transfer.destination.id)
  assert.equal(destination.locationId, garage.id)
  assert.deepEqual(destination.quantity, amount('25.123456', 'g'))
  // Source + destination = 149.999998g, with no floating-point arithmetic.
  const flourRows = (await read('/stock')).filter(row => row.match.item.id === flour.id)
  assert.equal(flourRows.length, 2)
  assert.deepEqual(flourRows.map(row => row.details.quantity.amount).sort(), ['124.876542', '25.123456'])
  assert.deepEqual(await read('/production-events/' + event.id), event, 'history must not change with later stock edits')
  assert.deepEqual(mutations, ['/production-events', consumePath, movePath])
  assert(inventory.every(url => url.includes('/api/boxtrack/v2/')), 'no v1 fallback')
  console.log('Verified browser production review/commit, exact unit conversion, overdraft denial, fractional consumption, movement and immutable lineage.')
  const output = 'docs/design/screenshots'
  await mkdir(output, { recursive: true })
  for (const [name, width, height] of [['desktop', 1440, 900], ['phone', 390, 844]]) {
    await page.setViewportSize({ width, height })
    await page.goto(origin + '/#/groups/' + group + '/stock-view/all')
    const list = page.locator('.stock-view-results')
    await list.getByText('×2', { exact: true }).first().waitFor()
    await list.getByText('· 124.876542g', { exact: true }).waitFor()
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    await page.screenshot({ path: output + '/stock-units-' + name + '.png', fullPage: true, animations: 'disabled' })
  }
  const box = (await read('/containers')).find(row => row.number === 43)
  assert(box, 'synthetic tools box')
  const additionsURL = /\/packing-continuation\/[^/]+\/additions\?/
  const fixture = [bread, flour, milk].map((product, i) => ({
    id: '018f0000-0000-7000-8000-00000000090' + i,
    kind: 'acquire', itemId: product.id, itemName: product.name, itemCategory: product.category,
    containerId: box.id, quantity: [amount('4', 'count'), amount('500.000000', 'g'), amount('250.500000', 'mL')][i],
    occurredAt: new Date().toISOString(), undoneAt: null,
  }))
  const intercept = async route => {
    if (route.request().method() !== 'GET') return route.continue()
    // This is deliberately synthetic display evidence, not a network
    // readback. Chromium already authenticated and verified real TLS above.
    // Playwright's Node-side route.fetch does not share the NSS fixture CA.
    return route.fulfill({ status: 200, json: { data: fixture,
      meta: { requestId: 'visual-quantity-fixture', page: 1, pageSize: 10, totalCount: fixture.length } } })
  }
  await page.route(additionsURL, intercept)
  try {
    await page.goto(origin + '/#/groups/' + group + '/boxes/' + box.id)
    await page.getByRole('button', { name: 'Add items to box', exact: true }).click()
    const screen = page.getByRole('region', { name: 'Quick packing' })
    const history = screen.locator('details[aria-label="Packing additions"]')
    await history.locator('summary').click()
    await history.getByText('Test bread ×4', { exact: true }).waitFor()
    await history.getByText('Test flour · 500g', { exact: true }).waitFor()
    await history.getByText('Test oat milk · 250.5mL', { exact: true }).waitFor()
    for (const [name, width, height] of [['desktop', 1440, 900], ['phone', 390, 844]]) {
      await page.setViewportSize({ width, height })
      await history.evaluate(el => el.scrollIntoView({ block: 'center' }))
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
      await page.screenshot({ path: output + '/packing-units-' + name + '.png', fullPage: true, animations: 'disabled' })
    }
    await page.unroute(additionsURL, intercept)
    await screen.getByRole('button', { name: 'Finish packing', exact: true }).click()
    await page.getByRole('checkbox', { name: /^Close these / }).uncheck()
    await page.getByRole('button', { name: 'Finish session', exact: true }).click()
    await screen.waitFor({ state: 'hidden' })
  } finally {
    await page.unroute(additionsURL, intercept)
  }
  await context.close()
  console.log('Verified authenticated measured search, route and recipe amounts in Chromium.')
} finally {
  await browser.close()
}
