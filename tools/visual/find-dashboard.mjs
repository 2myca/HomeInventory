import { chromium } from 'playwright'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
const require = createRequire(import.meta.url)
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

// Verify actual rendered button roles, including contextual CSS overrides.
async function checkActionColour(page, button, role) {
  await button.waitFor({ state: 'visible' })
  const expected = role === 'primary'
    ? { background: 'rgb(31, 74, 46)', color: 'rgb(255, 255, 255)', hover: 'rgb(23, 58, 36)' }
    : { background: 'rgb(201, 237, 97)', color: 'rgb(23, 58, 36)', hover: 'rgb(179, 214, 70)' }
  const styles = () => button.evaluate(element => {
    const style = getComputedStyle(element)
    return { background: style.backgroundColor, image: style.backgroundImage, color: style.color, border: style.borderTopColor }
  })
  await page.mouse.move(0, 0)
  const before = await styles()
  if (before.background !== expected.background || before.color !== expected.color || before.border !== expected.background || before.image !== 'none') {
    throw new Error(role + ' button palette mismatch: ' + JSON.stringify(before))
  }
  await button.hover()
  const hovered = await styles()
  if (hovered.background !== expected.hover || hovered.color !== expected.color || hovered.border !== expected.hover) {
    throw new Error(role + ' button hover mismatch: ' + JSON.stringify(hovered))
  }
  await page.mouse.move(0, 0)
  console.log('Verified ' + role + ' palette: ' + await button.innerText())
}

async function checkSearchFocus(page) {
  const input = page.getByRole('searchbox', { name: 'Search your inventory' })
  await input.waitFor({ state: 'visible' })
  await page.getByRole('button', { name: 'Search inventory', exact: true }).focus()
  await page.keyboard.press('Tab')
  const focus = await input.evaluate(node => {
    const form = node.closest('.search-form')
    const style = getComputedStyle(node), container = getComputedStyle(form)
    // Resolve the actual theme token to a browser-computed colour.
    const probe = document.createElement('span')
    probe.style.color = 'var(--color-primary)'
    form.append(probe)
    const primary = getComputedStyle(probe).color
    probe.remove()
    return {
      keyboard: document.activeElement === node && node.matches(':focus-visible'),
      within: form.matches(':focus-within'),
      ring: container.outlineStyle, width: parseFloat(container.outlineWidth),
      offset: parseFloat(container.outlineOffset), color: container.outlineColor, primary,
      inputOutline: style.outlineStyle, inputBorder: parseFloat(style.borderTopWidth),
      inputShadow: style.boxShadow,
    }
  })
  if (!focus.keyboard || !focus.within || focus.ring !== 'solid' || focus.width !== 3 || focus.offset <= 0 ||
      focus.color !== focus.primary || focus.inputOutline !== 'none' || focus.inputBorder !== 0 || focus.inputShadow !== 'none') {
    throw new Error('Expected exactly one visible container focus ring: ' + JSON.stringify(focus))
  }
  return focus
}

async function captureBoxDetail(page) {
  const box = page.getByRole('region', { name: 'Selected box details' })
  await box.waitFor({ state: 'visible' })
  const add = box.getByRole('button', { name: 'Add items to box', exact: true })
  await checkActionColour(page, add, 'scan')
  await checkActionColour(page, box.getByRole('button', { name: 'Print QR label', exact: true }), 'scan')
  await page.evaluate(async () => {
    await document.fonts.ready
    await Promise.all(Array.from(document.images, image => image.decode().catch(() => undefined)))
  })
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: join(output, 'find-box-detail.png'), animations: 'disabled', fullPage: false })
}

async function captureCreateBox(page) {
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Pack', exact: true }).click()
  await page.getByRole('button', { name: '+ Add a box', exact: true }).click()
  const form = page.getByRole('region', { name: 'Create box' })
  await form.waitFor({ state: 'visible' })
  await checkActionColour(page, form.getByRole('button', { name: 'Create box', exact: true }), 'primary')
  await page.screenshot({ path: join(output, 'find-create-box.png'), animations: 'disabled', fullPage: false })
  await form.getByRole('button', { name: 'Cancel', exact: true }).click()
  await form.waitFor({ state: 'hidden' })
}

// Only the disposable fixture is mutated. All session writes go through the
// real API; the HA-local owner has only one account.
async function seedPackingBoxes(page, groupId, labels, offset = 0) {
  const prefix = '/api/boxtrack/v1/groups/' + groupId
  const read = async () => {
    const response = await page.request.get(new URL(prefix + '/packing-session', base).href)
    if (!response.ok()) throw new Error('Could not read fixture packing session: ' + response.status())
    return (await response.json()).data
  }
  const post = async (path, data, receipt) => {
    const response = await page.request.post(new URL(prefix + path, base).href, {
      data, headers: { Origin: base.origin, 'X-CSRF': '1', ...(receipt ? { 'Idempotency-Key': receipt } : {}) },
    })
    if (!response.ok()) throw new Error('Fixture POST ' + path + ': ' + response.status() + ' ' + await response.text())
    return (await response.json()).data
  }
  let packingSession = await read()
  const original = packingSession.activeBoxId
  for (const [index, label] of labels.entries()) {
    const created = await post('/containers', { label, locationId: null }, 'visual-packing-' + (offset + index + 1))
    if (label === 'Winter linens') await post('/packing-session/boxes/' + created.id + '/close', { expectedSessionId: packingSession.sessionId })
    packingSession = await post('/packing-session/boxes', { containerId: created.id, expectedSessionId: packingSession.sessionId })
  }
  await post('/packing-session/active', { containerId: original, expectedSessionId: packingSession.sessionId })
  return read()
}

async function checkPackingTabs(screen) {
  const strip = screen.locator('.comb-pack-tabs')
  await strip.waitFor({ state: 'visible' })
  const geometry = await strip.evaluate(el => {
    const root = el.getBoundingClientRect()
    const buttons = [...el.querySelectorAll('button')]
    return { client: el.clientWidth, scroll: el.scrollWidth, count: el.querySelectorAll('[role="tab"]').length,
      fits: buttons.every(button => {
        const rect = button.getBoundingClientRect()
        return rect.width >= 44 && rect.height >= 44 && rect.left >= root.left - 1 && rect.right <= root.right + 1
      }) }
  })
  if (!geometry.fits || geometry.scroll > geometry.client + 1) throw new Error('Packing tabs must fit without horizontal scrolling: ' + JSON.stringify(geometry))
  const active = screen.getByRole('tab', { selected: true })
  if (await active.count() !== 1 ||
      await screen.getByRole('tabpanel').getAttribute('aria-labelledby') !== await active.getAttribute('id') ||
      await active.getAttribute('aria-controls') !== await screen.getByRole('tabpanel').getAttribute('id')) {
    throw new Error('Packing active tab and panel must reference each other')
  }
  return geometry
}

// HA-local has one account. For this desktop-only presentation fixture,
// inject a synthetic partner into the genuine read projection, never into
// a mutation or persistence layer. Remove the intercept after the capture.
async function captureDesktopTabs(page, groupId) {
  const verified = await seedPackingBoxes(page, groupId, ['Sorting supplies', 'Winter linens', 'Tools'])
  if (verified.boxes.length !== 4) throw new Error('Expected four desktop fixture boxes')
  const partnerBox = verified.boxes.find(entry => entry.box.id !== verified.activeBoxId && entry.state !== 'closed').box.id
  const partner = { accountId: '018f0000-0000-7000-8000-000000009999', displayName: 'Pat' }
  const reads = /\/packing-session$|\/packing-states\?/
  await page.route(reads, async route => {
    if (route.request().method() !== 'GET') return route.continue()
    const response = await route.fetch()
    if (!response.ok()) return route.fulfill({ response })
    const json = await response.json()
    const entries = Array.isArray(json.data) ? json.data : json.data.boxes
    for (const entry of entries) {
      if ((entry.box?.id ?? entry.containerId) === partnerBox) entry.packingBy.push(partner)
    }
    return route.fulfill({ response, json })
  })
  try {
    await page.goto(new URL('/#/home', base).href)
    await page.reload()
    await page.getByRole('button', { name: 'Packing, 4 boxes open', exact: true }).click()
    const screen = page.getByRole('region', { name: 'Quick packing' })
    await screen.getByRole('tab', { name: /Packing with Pat/ }).waitFor({ state: 'visible' })
    await page.getByText('Loading box contents…', { exact: true }).waitFor({ state: 'hidden' })
    const geometry = await checkPackingTabs(screen)
    if (geometry.count !== 4 || await screen.locator('.comb-pack-tab-presence').count() !== 1) throw new Error('Expected four tabs and one synthetic partner')
    if (await page.locator('#modern-search').getAttribute('placeholder') !== 'Search everything') throw new Error('Active packing must use global search')
    if (await page.locator('.comb-top-search').evaluate(el => el.getBoundingClientRect().width) > 561) throw new Error('Desktop shared search exceeds 560px')
    await page.screenshot({ path: join(output, 'find-pack-tabs-desktop.png'), animations: 'disabled', fullPage: false })
  } finally { await page.unroute(reads) }
}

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
  const recent = (id) => page.waitForResponse(response =>
    response.url().endsWith('/recent-views') &&
    response.request().method() === 'POST' &&
    response.ok() &&
    response.request().postDataJSON().resourceId === id
  )
  // Ensure the disposable fixture has recognisable top-level rooms and a
  // nested shelf, without replacing or mutating any existing records.
  const known = await records('/locations?pageSize=200')
  async function ensureLocation(name, parentId = null) {
    const prior = known.find(row => row.name === name && row.parentId === parentId)
    if (prior) return prior
    const response = await page.request.post(new URL(api + '/locations', base).href, {
      data: { name, parentId }, headers: { Origin: base.origin, 'X-CSRF': '1', 'Idempotency-Key': 'visual-home-' + name.toLowerCase().replace(/[^a-z0-9]+/g, '-') },
    })
    if (!response.ok()) throw new Error('Could not seed synthetic place: ' + name + ' (' + response.status() + ')')
    const location = (await response.json()).data
    known.push(location)
    return location
  }
  const locations = []
  for (const name of ['Garage', 'Kitchen', 'Storage room']) locations.push(await ensureLocation(name))
  await ensureLocation('Visual upper shelf', locations[0].id)
  const items = (await records('/catalogue-items')).slice(0, 3)
  const boxes = (await records('/containers')).slice(0, 3)
  if (!locations.length || !items.length || !boxes.length) throw new Error('Expected populated CI fixture')
  // Use existing shareable resource routes: duplicate names or parent-path
  // labels must not make the fixture's record selection ambiguous.
  for (const [kind, entries] of [['locations', locations], ['items', items], ['boxes', boxes]]) {
    for (const record of entries) {
      await Promise.all([recent(record.id), page.goto(new URL('/#/groups/' + groupId + '/' + kind + '/' + record.id, base).href)])
    }
  }
  await captureBoxDetail(page)
  const packing = page.waitForResponse(response => response.url().endsWith('/packing-session/boxes') && response.request().method() === 'POST' && response.ok())
  await Promise.all([packing, page.getByRole('button', { name: 'Add items to box', exact: true }).click()])
  const screen = page.getByRole('region', { name: 'Quick packing' })
  await screen.waitFor({ state: 'visible' })
  await page.getByText('Loading box contents…', { exact: true }).waitFor({ state: 'hidden' })
  await page.screenshot({ path: join(output, 'find-pack-screen-desktop.png'), animations: 'disabled', fullPage: false })
  await captureDesktopTabs(page, groupId)
  // Reload Home, keeping the persisted packing session and actual recent views.
  await page.goto(new URL('/?visual=1#/home', base).href)
}

async function checkDecorativeImage(image, name) {
  await image.waitFor({ state: 'visible' })
  const valid = await image.evaluate(async element => {
    await element.decode()
    return element.alt === '' && element.naturalWidth > 0
  })
  if (!valid) throw new Error(name + ' must be loaded and decorative')
}

// Geometry can be fractional while an ancestor is sliding in. Require two
// consecutive unchanged animation frames and no running finite ancestor animation.
async function waitForStableBox(locator, timeout = 5000) {
  await locator.waitFor({ state: 'visible', timeout })
  return locator.evaluate((element, timeout) => new Promise((resolve, reject) => {
    let previous = '', stable = 0, frame
    const timer = setTimeout(() => { cancelAnimationFrame(frame); reject(new Error('Bounding box did not settle')) }, timeout)
    const sample = () => {
      const rect = element.getBoundingClientRect()
      const value = JSON.stringify([rect.x, rect.y, rect.width, rect.height])
      let animating = false
      for (let node = element; node; node = node.parentElement) {
        animating ||= node.getAnimations().some(a => a.playState === 'running' &&
          Number.isFinite(a.effect?.getComputedTiming().endTime))
      }
      stable = !animating && value === previous && rect.width > 0 && rect.height > 0 ? stable + 1 : 0
      previous = value
      if (stable >= 2) {
        clearTimeout(timer)
        resolve({ x: rect.x, y: rect.y, width: rect.width, height: rect.height })
      } else frame = requestAnimationFrame(sample)
    }
    frame = requestAnimationFrame(sample)
  }), timeout)
}

async function checkDoneSheetTargets(sheet) {
  const buttons = await sheet.getByRole('button').all()
  const targets = await Promise.all(buttons.map(button => waitForStableBox(button)))
  if (!targets.length || targets.some(rect => rect.width < 44 || rect.height < 44)) {
    throw new Error('Done sheet buttons must be 44px targets')
  }
}

// Phase 3a-1: phone captures of the packing screen and quick capture sheet,
// using the empty packing session the desktop fixture exercise started.
// Only the disposable CI fixture is written to when a grouped row is needed.
// Phase 6c-1: seed an isolated Type, then exercise its actual edit route
// and writes through the UI. Do not add placements or use household data.
async function captureTypeEditors(page, groupId, name) {
  const api = '/api/boxtrack/v1/groups/' + groupId + '/catalogue-items'
  const headers = key => ({ Origin: base.origin, 'X-CSRF': '1', 'Idempotency-Key': 'visual-type-' + name + '-' + key })
  const created = await page.request.post(new URL(api, base).href, {
    headers: headers('create'), data: { name: 'Visual USB-C cable ' + name, category: 'Electronics', upc: 'ABC-123' },
  })
  if (!created.ok()) throw new Error('Could not seed synthetic Type: ' + created.status())
  const { data: item } = await created.json()
  const typeUrl = api + '/' + item.id
  for (const detail of [
    { key: 'length', label: 'Length', kind: 'number', unit: 'cm', splitsDisplay: true },
    { key: 'colour', label: 'Colour', kind: 'choice_single', options: [{ key: 'black', label: 'Black' }, { key: 'white', label: 'White' }], splitsDisplay: true },
    { key: 'notes', label: 'Notes', kind: 'long_text' },
  ]) {
    const response = await page.request.post(new URL(typeUrl + '/details', base).href, { data: detail, headers: headers(detail.key) })
    if (!response.ok()) throw new Error('Could not seed synthetic detail: ' + response.status())
  }
  let version = item.version
  for (const code of ['000123456789', '000987654321']) {
    const response = await page.request.patch(new URL(typeUrl + '/barcodes', base).href, {
      data: { action: 'add', code }, headers: { ...headers(code), 'If-Match': '"' + version + '"' },
    })
    if (!response.ok()) throw new Error('Could not seed synthetic barcode: ' + response.status())
    version = (await response.json()).data.version
  }
  await page.goto(new URL('/#/groups/' + groupId + '/items/' + item.id + '/edit', base).href)
  const editor = page.getByRole('dialog', { name: 'Edit catalogue item', exact: true })
  await editor.waitFor({ state: 'visible' })
  const details = editor.getByRole('region', { name: 'Details', exact: true })
  const barcodes = editor.getByRole('region', { name: 'Barcodes', exact: true })
  await details.getByRole('button', { name: 'Edit Colour' }).waitFor()
  await barcodes.getByText('000123456789', { exact: true }).waitFor()
  await details.getByRole('heading', { name: 'Details' }).evaluate(el => el.scrollIntoView({ block: 'start' }))
  await page.screenshot({ path: join(output, 'find-type-details-' + name + '.png'), animations: 'disabled' })
  const edit = details.getByRole('button', { name: 'Edit Colour' })
  await edit.focus()
  await page.keyboard.press('Enter')
  const options = page.getByRole('dialog', { name: 'Edit detail', exact: true })
  await options.waitFor({ state: 'visible' })
  await options.getByLabel('Option 1', { exact: true }).waitFor()
  await options.getByLabel('Option 1', { exact: true }).fill('Charcoal')
  await page.screenshot({ path: join(output, 'find-type-options-' + name + '.png'), animations: 'disabled' })
  await options.getByRole('button', { name: 'Save', exact: true }).click()
  await options.waitFor({ state: 'hidden' })
  await details.locator('[aria-label="Edit Colour"]:focus').waitFor({ state: 'visible' })
  await barcodes.getByRole('heading', { name: 'Barcodes' }).evaluate(el => el.scrollIntoView({ block: 'start' }))
  await page.screenshot({ path: join(output, 'find-type-barcodes-' + name + '.png'), animations: 'disabled' })
  await barcodes.getByRole('button', { name: 'Add', exact: true }).click()
  const codePicker = page.getByRole('dialog', { name: 'Scan or enter code', exact: true })
  await codePicker.getByLabel('Barcode', { exact: true }).fill('000111222333')
  await codePicker.getByRole('button', { name: 'Add', exact: true }).click()
  await codePicker.waitFor({ state: 'hidden' })
  await barcodes.getByText('000111222333', { exact: true }).waitFor()
  const category = editor.getByRole('combobox', { name: 'Category (optional)' })
  const categoryName = 'Visual cables ' + name
  await category.fill(categoryName)
  await editor.getByRole('option', { name: "Create '" + categoryName + "'" }).waitFor()
  await category.press('ArrowDown')
  await category.press('Enter')
  await editor.getByRole('button', { name: 'Save', exact: true }).click()
  await editor.waitFor({ state: 'hidden' })
  const current = await page.request.get(new URL(typeUrl, base).href)
  const saved = (await current.json()).data.item
  if (!current.ok() || saved.category !== categoryName || saved.upc !== 'ABC-123' || !saved.barcodes.includes('000111222333') ||
      saved.details.find(detail => detail.key === 'colour')?.options[0]?.key !== 'black' ||
      saved.details.find(detail => detail.key === 'colour')?.options[0]?.label !== 'Charcoal')
    throw new Error('Type edit did not preserve stable keys, legacy text and leading zeros')
}

// #286: open a real household Store read against the disposable synthetic fixture.
async function captureStoreSuggestions(page, store, name, area) {
  await store.evaluate(el => el.scrollIntoView({ block: 'center' }))
  await store.fill('Sample')
  const list = page.locator('[id="' + await store.getAttribute('aria-controls') + '"]')
  const match = list.getByRole('option', { name: 'Sample store', exact: true })
  await match.waitFor({ state: 'visible' })
  await list.getByRole('option', { name: 'Use "Sample"', exact: true }).waitFor()
  // Playwright visibility alone does not prove that a dialog's scroll area
  // or another control did not clip or cover the fixed-position list.
  if (!await match.evaluate(el => {
    const rect = el.getBoundingClientRect()
    const hit = document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2)
    return rect.height >= 44 && el.contains(hit)
  })) throw new Error('Store suggestions are not accessible in ' + area + ' (' + name + ')')
  await page.screenshot({ path: join(output, area + '-store-suggestions-' + name + '.png'), animations: 'disabled' })
  await match.click()
  if (await store.inputValue() !== 'Sample store' || await store.getAttribute('aria-expanded') !== 'false')
    throw new Error('Store suggestion did not fill the field and close the list')
}

// Phase 6c-2: synthetic Type and two segments, same server display group
// but different intended uses and record-only purchase data.
async function captureStockDetails(page, groupId, name) {
  const root = '/api/boxtrack/v1/groups/' + groupId
  const url = path => new URL(root + path, base).href
  const headers = (key, version) => ({ Origin: base.origin, 'X-CSRF': '1',
    ...(key ? { 'Idempotency-Key': 'visual-stock-details-' + name + '-' + key } : {}),
    ...(version === undefined ? {} : { 'If-Match': '"' + version + '"' }) })
  async function write(method, path, body, key, version) {
    const result = await page.request[method](url(path), { data: body, headers: headers(key, version) })
    if (!result.ok()) throw new Error('Stock detail fixture write failed: ' + path + ' ' + result.status() + ' ' + await result.text())
    return (await result.json()).data
  }
  const item = await write('post', '/catalogue-items', { name: 'Visual cable ' + name, category: 'Electronics' }, 'type')
  const box = await write('post', '/containers', { label: 'Visual detail stock ' + name, locationId: null }, 'box')
  const typePath = '/catalogue-items/' + item.id
  const length = await write('post', typePath + '/details', { key: 'length', label: 'Length', kind: 'number', unit: "'", splitsDisplay: true }, 'length')
  const colour = await write('post', typePath + '/details', { key: 'colour', label: 'Colour', kind: 'choice_single',
    options: [{ key: 'white', label: 'White' }, { key: 'black', label: 'Black' }], splitsDisplay: true }, 'colour')
  const notes = await write('post', typePath + '/details', { key: 'notes', label: 'Notes', kind: 'long_text' }, 'notes')
  const first = await write('post', '/containers/' + box.id + '/placements', { itemId: item.id, quantity: 4 }, 'pack')
  const values = { details: [{ definitionId: length.id, value: '3' }, { definitionId: colour.id, value: 'white' },
    { definitionId: notes.id, value: 'Synthetic fixture' }], purchaseStore: 'Sample store' }
  const segment = await write('patch', '/placements/' + first.id + '/details', values, 'details', first.version)
  const split = await write('patch', '/placements/' + first.id + '/details', { purchaseStore: 'Other store', quantity: 1 }, 'split', segment.source.version)
  await write('patch', '/placements/' + first.id + '/stock-details', { action: 'allocate', quantity: 3, purpose: 'household' }, null, split.source.version)
  await write('patch', '/placements/' + split.created.placementId + '/stock-details', { action: 'allocate', quantity: 1, purpose: 'sale' }, null, split.created.version)
  await page.goto(new URL('/#/groups/' + groupId + '/items/' + item.id, base).href)
  const stock = page.getByRole('region', { name: 'Item stock places' })
  const row = stock.locator('.item-stock-row')
  await row.getByText('×4', { exact: true }).waitFor()
  await row.getByText('For sale · 1', { exact: true }).waitFor()
  await row.getByText('Household · 3', { exact: true }).waitFor()
  if (await row.count() !== 1) throw new Error('Server group repeated on same page')
  await row.scrollIntoViewIfNeeded()
  await page.screenshot({ path: join(output, 'stock-details-group-' + name + '.png'), animations: 'disabled' })
  const show = row.getByRole('button', { name: /^Expand / })
  await show.focus()
  await page.keyboard.press('Enter')
  await row.locator('.stock-unit-list li').nth(3).locator('.stock-primary').waitFor()
  if (await row.getByRole('button', { name: /^Collapse / }).getAttribute('aria-expanded') !== 'true') throw new Error('Group chevron did not expand')
  await row.locator('.stock-unit-list').scrollIntoViewIfNeeded()
  await page.screenshot({ path: join(output, 'stock-details-expanded-' + name + '.png'), animations: 'disabled' })
  const edit = row.getByRole('button', { name: /^More actions for / }).first()
  await edit.evaluate(el => el.scrollIntoView({ block: 'center' }))
  await edit.click()
  const menu = page.getByRole('menu', { name: /^More actions for / })
  await menu.waitFor()
  const expectedActions = ['View', 'Go to box', 'Move', 'Details', 'Intended use & batch']
  if (JSON.stringify(await menu.getByRole('menuitem').allTextContents()) !== JSON.stringify(expectedActions))
    throw new Error('Group menu order or visibility changed')
  await page.screenshot({ path: join(output, 'stock-details-menu-' + name + '.png'), animations: 'disabled' })
  await page.keyboard.press('Escape')
  await menu.waitFor({ state: 'hidden' })
  const openDetails = async () => {
    await edit.click()
    await page.getByRole('menuitem', { name: 'Details', exact: true }).click()
  }
  const requests = []
  const recordRequest = request => {
    const path = new URL(request.url()).pathname
    if (path.startsWith(root + '/placements/') || path === root + typePath + '/details') requests.push({ method: request.method(), path })
  }
  page.on('request', recordRequest)
  await openDetails()
  const dialog = page.getByRole('dialog', { name: 'Edit details', exact: true })
  await dialog.getByLabel('Apply to how many?', { exact: true }).waitFor()
  if (await dialog.getByLabel('Apply to how many?', { exact: true }).inputValue() !== '4') throw new Error('Group editor did not default to all')
  if (!await dialog.getByRole('button', { name: 'Save', exact: true }).isDisabled()) throw new Error('Unchanged editor enabled Save')
  await dialog.getByLabel('Apply to how many?', { exact: true }).fill('2')
  const store = dialog.getByLabel('Store', { exact: true })
  if (await store.getAttribute('placeholder') !== 'Mixed' || await store.inputValue() !== '') throw new Error('Mixed store was not shown as a placeholder')
  if (requests.length !== 1 || requests[0].method !== 'GET' || !requests[0].path.endsWith('/group-details'))
    throw new Error('Group opening did not use exactly one read: ' + JSON.stringify(requests))
  // Bring the actual mixed field and its explicit Clear into both viewports.
  await store.locator('..').scrollIntoViewIfNeeded()
  await page.screenshot({ path: join(output, 'stock-details-edit-' + name + '.png'), animations: 'disabled' })
  await captureStoreSuggestions(page, store, name, 'stock-details')
  await page.keyboard.press('Escape')
  await dialog.waitFor({ state: 'hidden' })
  if (!await edit.evaluate(el => document.activeElement === el)) throw new Error('Stock details focus not restored')
  requests.length = 0
  await openDetails()
  await dialog.getByLabel('Apply to how many?', { exact: true }).fill('2')
  await dialog.getByLabel('Store', { exact: true }).fill('New store')
  await dialog.getByRole('button', { name: 'Save', exact: true }).click()
  await dialog.waitFor({ state: 'hidden' })
  page.off('request', recordRequest)
  if (requests.length !== 2 || requests[0].method !== 'GET' || requests[1].method !== 'PATCH' ||
      requests.some(request => !request.path.endsWith('/group-details')))
    throw new Error('Group edit did not use one read and one write: ' + JSON.stringify(requests))
  const toast = page.locator('.comb-toast').filter({ hasText: 'Details saved' })
  await toast.getByRole('button', { name: 'Undo', exact: true }).click()
  await page.locator('.comb-toast').filter({ hasText: 'Details restored' }).waitFor()
  const restored = await page.request.get(url('/placements/' + first.id))
  const restoredOther = await page.request.get(url('/placements/' + split.created.placementId))
  if (!restored.ok() || (await restored.json()).data.purchaseStore !== 'Sample store' ||
      !restoredOther.ok() || (await restoredOther.json()).data.purchaseStore !== 'Other store')
    throw new Error('Stock detail Undo did not restore original values')
}

// #250: exercise both tabs and the shared currency search on a genuine
// one-unit purchase in the disposable fixture. All purchase changes go via UI.
async function captureSettings(page, groupId, name) {
  const root = '#/groups/' + groupId + '/settings'
  const mobile = name === 'mobile'
  const nav = page.getByRole('navigation', { name: 'Settings tabs' })
  const section = page.getByRole('region', { name: 'Settings', exact: true })
  await page.goto(new URL('/#/settings', base).href)
  await section.getByRole('combobox', { name: 'Default currency', exact: true }).waitFor()
  if (!await section.getByRole('combobox', { name: 'Default currency', exact: true }).evaluate(el =>
    el instanceof HTMLSelectElement && el.classList.contains('select-field') &&
    el.getBoundingClientRect().height >= 44 && getComputedStyle(el).appearance === 'none'))
    throw new Error('Household currency does not use the shared native select')
  if (!page.url().endsWith(root + '/household')) throw new Error('Legacy Settings did not redirect to Household')
  await page.goto(new URL('/' + root + '/account', base).href)
  await section.getByRole('combobox', { name: 'Default currency', exact: true }).waitFor()
  if (!page.url().endsWith(root + '/household')) throw new Error('Hidden Account URL did not redirect to Household')
  const mainNav = page.getByRole('navigation', { name: 'Main navigation' })
  await mainNav.getByRole('button', { name: 'Home', exact: true }).click()
  await page.getByRole('heading', { level: 1, name: 'Home', exact: true }).waitFor()
  if (mobile) {
    await mainNav.getByRole('button', { name: 'More', exact: true }).click()
    await page.getByRole('navigation', { name: 'More destinations' }).getByRole('button', { name: 'Settings', exact: true }).click()
  } else {
    await mainNav.getByRole('button', { name: 'Settings', exact: true }).click()
  }
  await section.getByRole('combobox', { name: 'Default currency', exact: true }).waitFor()
  if (!page.url().endsWith(root + '/household')) throw new Error('Settings entry did not open Household')
  await page.screenshot({ path: join(output, 'find-settings-default-' + name + '.png'), animations: 'disabled' })
  if (mobile) {
    await nav.waitFor({ state: 'hidden' })
    await section.getByRole('button', { name: 'Back', exact: true }).click()
    await nav.waitFor()
    if (!page.url().endsWith(root) || await section.locator('.settings-groups').count()) throw new Error('Phone Settings Back did not open the list')
    await page.screenshot({ path: join(output, 'find-settings-list-mobile.png'), animations: 'disabled' })
  } else if ((await nav.locator('[aria-current="page"]').innerText()).trim() !== 'Household') throw new Error('Household is not the selected Settings tab')
  const names = ['Household', 'Workspaces', 'Scanner']
  if (JSON.stringify(await nav.getByRole('button').evaluateAll(buttons => buttons.map(button => button.textContent.replace('›', '').trim()))) !== JSON.stringify(names))
    throw new Error('Unexpected visible Settings tabs')
  for (const tab of names) {
    await nav.getByRole('button', { name: tab, exact: true }).click()
    if (!page.url().endsWith(root + '/' + tab.toLowerCase())) throw new Error('Wrong Settings URL for ' + tab)
    if (mobile) await nav.waitFor({ state: 'hidden' })
    if (tab === 'Household') {
      await section.getByRole('combobox', { name: 'Default currency', exact: true }).waitFor()
      await section.getByRole('switch', { name: 'Online barcode lookup', exact: true }).waitFor()
      await section.getByRole('region', { name: 'Purchases & warranties' }).getByRole('button', { name: 'Manage' }).waitFor()
      await section.getByRole('combobox', { name: 'Default currency', exact: true }).selectOption('more')
      await section.getByRole('combobox', { name: 'Search currencies', exact: true }).waitFor()
      await section.getByRole('combobox', { name: 'Search currencies', exact: true }).fill('Swedish krona')
      await section.getByRole('option', { name: /SEK/ }).waitFor()
      await page.screenshot({ path: join(output, 'find-settings-currency-picker-' + name + '.png'), animations: 'disabled' })
      await section.getByRole('button', { name: 'Cancel currency search' }).click()
    } else if (tab === 'Workspaces') {
      await section.getByRole('region', { name: 'Visible workspaces' }).getByRole('switch').first().waitFor()
      if (await section.getByRole('region', { name: 'Purchases & warranties' }).count()) throw new Error('Warranty policies remain in Workspaces')
    } else if (tab === 'Scanner') {
      await section.getByRole('switch', { name: 'Beep when a code is scanned' }).waitFor()
    }
    if (await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth))
      throw new Error('Settings horizontal overflow: ' + tab + ' ' + name)
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.screenshot({ path: join(output, 'find-settings-' + tab.toLowerCase() + '-' + name + '.png'), animations: 'disabled' })
    if (tab === 'Household' && mobile) {
      await section.getByRole('region', { name: 'Purchases & warranties' }).scrollIntoViewIfNeeded()
      await page.screenshot({ path: join(output, 'find-settings-household-mobile-bottom.png'), animations: 'disabled' })
    }
    if (mobile) {
      await section.getByRole('button', { name: 'Back', exact: true }).click()
      await nav.waitFor()
      if (!page.url().endsWith(root)) throw new Error('Settings Back did not return to list')
    }
  }
}

async function capturePurchaseOverlay(page, groupId, name) {
  const root = '/api/boxtrack/v1/groups/' + groupId
  async function create(path, data, key) {
    const result = await page.request.post(new URL(root + path, base).href, {
      data, headers: { Origin: base.origin, 'X-CSRF': '1', 'Idempotency-Key': 'visual-purchase-' + name + '-' + key },
    })
    if (!result.ok()) throw new Error('Purchase fixture creation failed: ' + path + ' ' + result.status())
    return (await result.json()).data
  }
  const item = await create('/catalogue-items', { name: 'Visual cordless drill ' + name, category: 'Tools' }, 'item')
  const box = await create('/containers', { label: 'Visual purchase ' + name, locationId: null }, 'box')
  const placement = await create('/containers/' + box.id + '/placements', { itemId: item.id, quantity: 1 }, 'pack')
  const extension = await create('/warranty-policies', {
    name: 'Sample extended cover ' + name, mode: 'double', fixedDuration: null, fixedUnit: null,
    capDuration: 1, capUnit: 'years', capBasis: 'additional',
  }, 'policy')
  await page.goto(new URL('/#/groups/' + groupId + '/items/' + item.id + '/stock/' + placement.id + '/purchase', base).href)
  const dialog = page.getByRole('dialog', { name: 'Purchase & warranty', exact: true })
  const purchase = dialog.getByRole('tabpanel', { name: 'Purchase', exact: true })
  const warranty = dialog.getByRole('tabpanel', { name: 'Warranty', exact: true })
  const purchaseTab = dialog.getByRole('tab', { name: 'Purchase', exact: true })
  const warrantyTab = dialog.getByRole('tab', { name: 'Warranty', exact: true })
  const currency = purchase.getByLabel('Currency', { exact: true })
  await purchase.getByLabel('Unit purchase price').waitFor({ state: 'visible' })
  if (!await currency.evaluate(el => {
    const money = el.closest('.purchase-money-row').querySelector('.purchase-money-field')
    const a = el.getBoundingClientRect(), b = money.getBoundingClientRect()
    const selectStyle = getComputedStyle(el), priceStyle = getComputedStyle(money)
    return el instanceof HTMLSelectElement && el.classList.contains('select-field') &&
      Math.abs(a.height - b.height) < 1 && Math.abs(a.top - b.top) < 1 && a.height >= 44 &&
      selectStyle.borderColor === priceStyle.borderColor && selectStyle.borderRadius === priceStyle.borderRadius &&
      selectStyle.appearance === 'none' && selectStyle.backgroundImage !== 'none'
  })) throw new Error('Currency and price control geometry/style differ')
  const closeTarget = await dialog.getByRole('button', { name: 'Close dialog', exact: true }).boundingBox()
  if (!closeTarget || closeTarget.width < 44 || closeTarget.height < 44) throw new Error('Purchase close target smaller than 44px')
  await purchase.getByLabel('Purchase date').fill('2026-12-28')
  await currency.selectOption('CAD')
  await purchase.getByLabel('Unit purchase price').fill('129.99')
  const store = purchase.getByLabel('Store', { exact: true })
  await captureStoreSuggestions(page, store, name, 'purchase')
  await store.fill('Sample hardware')
  await store.press('Tab')
  await page.screenshot({ path: join(output, 'find-purchase-' + name + '.png'), animations: 'disabled' })
  await currency.selectOption('more')
  const picker = purchase.getByRole('combobox', { name: 'Search currencies' })
  await picker.fill('krona')
  await purchase.getByRole('option', { name: /SEK/ }).waitFor({ state: 'visible' })
  if (!await picker.evaluate(el => document.activeElement === el)) throw new Error('Currency search did not receive focus')
  await page.screenshot({ path: join(output, 'find-purchase-currencies-' + name + '.png'), animations: 'disabled' })
  const cancelSearch = purchase.getByRole('button', { name: 'Cancel currency search', exact: true })
  if (!await cancelSearch.evaluate(el => {
    const rect = el.getBoundingClientRect()
    return el.contains(document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2))
  })) throw new Error('Currency results obscure their Cancel action')
  await cancelSearch.click()
  await picker.waitFor({ state: 'hidden' })
  if (!await currency.evaluate(el => document.activeElement === el)) throw new Error('Cancel did not restore currency focus')
  await currency.selectOption('more')
  await picker.fill('krona')
  await purchase.getByRole('option', { name: /SEK/ }).waitFor({ state: 'visible' })
  await picker.press('ArrowDown')
  await picker.press('Enter')
  await picker.waitFor({ state: 'hidden' })
  if (!await currency.evaluate(el => document.activeElement === el)) throw new Error('Currency focus not restored')
  await currency.selectOption('CAD')
  await warrantyTab.click()
  const prompt = dialog.getByRole('dialog', { name: 'Unsaved changes' })
  if (await prompt.isVisible()) throw new Error('Tab switch prompted to discard')
  if (!await warrantyTab.evaluate(el => document.activeElement === el)) throw new Error('Warranty tab did not receive focus')
  await warranty.getByLabel('Manufacturer warranty', { exact: true }).fill('1')
  await warrantyTab.focus()
  await page.keyboard.press('ArrowLeft')
  if (!await purchaseTab.evaluate(el => document.activeElement === el)) throw new Error('Purchase tab did not receive keyboard focus')
  if (await purchase.getByLabel('Unit purchase price').inputValue() !== '129.99') throw new Error('Tab switch lost the price draft')
  await purchase.getByLabel('Unit purchase price').fill('129.999')
  await warrantyTab.click()
  await dialog.getByRole('tab', { name: 'Purchase, has errors', exact: true }).waitFor()
  await page.screenshot({ path: join(output, 'find-purchase-tab-error-' + name + '.png'), animations: 'disabled' })
  await dialog.getByRole('button', { name: 'Save', exact: true }).click()
  // The panel's accessible name includes "has errors" until the field is fixed.
  const invalidAmount = dialog.getByLabel('Unit purchase price')
  if (!await invalidAmount.evaluate(el => document.activeElement === el)) throw new Error('Save did not focus invalid price')
  await invalidAmount.fill('129.99')
  await warrantyTab.click()
  if (await warranty.getByLabel('Manufacturer warranty', { exact: true }).inputValue() !== '1') throw new Error('Tab switch lost warranty draft')
  await dialog.getByRole('button', { name: 'Close dialog', exact: true }).click()
  await prompt.getByRole('button', { name: 'Keep editing' }).click()
  await prompt.waitFor({ state: 'hidden' })
  await warranty.getByText('Save to see when coverage ends.').waitFor()
  if (await dialog.getByRole('button', { name: 'Save', exact: true }).count() !== 1) throw new Error('Expected a single Save action')
  const extended = warranty.getByRole('region', { name: 'Extended warranty', exact: true })
  await extended.getByText('None', { exact: true }).waitFor()
  await page.screenshot({ path: join(output, 'find-warranty-' + name + '.png'), animations: 'disabled' })
  const policySearch = extended.getByRole('combobox', { name: 'Extension policy', exact: true })
  await policySearch.fill(extension.name)
  await policySearch.press('Enter')
  await extended.getByRole('option', { name: new RegExp(extension.name) }).waitFor({ state: 'visible' })
  await policySearch.press('ArrowDown')
  await policySearch.press('Enter')
  await extended.getByText('Selected:', { exact: true }).waitFor()
  await purchaseTab.click()
  if (await prompt.isVisible()) throw new Error('Policy draft blocked tab change')
  await dialog.getByRole('button', { name: 'Save', exact: true }).click()
  await dialog.getByRole('status').filter({ hasText: /^Saved\.$/ }).waitFor()
  await warrantyTab.click()
  await warranty.getByText('Covered until 28 Dec 2027 · manufacturer', { exact: true }).waitFor()
  await extended.getByText('Saved version 1', { exact: false }).waitFor()
  await extended.getByText('Estimated extension ends 28 Dec 2028', { exact: true }).waitFor()
  await dialog.evaluate(el => { el.scrollTop = 0 })
  await page.screenshot({ path: join(output, 'find-warranty-policy-' + name + '.png'), animations: 'disabled' })
  if (await dialog.evaluate(el => el.scrollWidth > el.clientWidth)) throw new Error('Purchase dialog overflows horizontally')
  await dialog.getByRole('button', { name: 'Done', exact: true }).click()
  await dialog.waitFor({ state: 'hidden' })
  // Closing precedes the asynchronous item/stock readback, which keeps
  // navigation deliberately locked. Verify the actual refreshed UI too.
  await page.getByRole('region', { name: 'Details for this unit' }).getByText('28 Dec 2027', { exact: true }).waitFor()
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Find', exact: true })
    .and(page.locator('button:not(:disabled)')).waitFor({ state: 'visible' })
  const result = await page.request.get(new URL(root + '/placements/' + placement.id + '/warranty-policy', base).href)
  const savedState = (await result.json()).data
  const saved = savedState.purchase
  if (savedState.policy?.id !== extension.id || savedState.policy.version !== extension.version ||
      savedState.estimatedExtendedExpiry !== '2028-12-28') throw new Error('Household warranty policy did not persist')
  if (!result.ok() || saved.currency !== 'CAD' || !/^129\.990*$/.test(saved.amount) ||
      saved.purchaseDate !== '2026-12-28' || saved.store !== 'Sample hardware' || saved.warrantyDuration !== 1 || saved.warrantyUnit !== 'years')
    throw new Error('Purchase and warranty did not preserve each other’s saved fields')
}

async function capturePacking(page) {
  const session = await page.request.get(new URL('/api/local-auth/v1/session', base).href)
  const { groupId } = await session.json()
  const items = await page.request.get(new URL('/api/boxtrack/v1/groups/' + groupId + '/catalogue-items', base).href)
  const term = ((await items.json()).data[0]?.name ?? '').split(/\s+/)[0]
  if (!term) throw new Error('Expected a fixture catalogue item for the capture screenshot')
  // The desktop fixture left four boxes open. Add two more so some
  // tabs cannot fit in the phone viewport, including a closed open box.
  const verified = await seedPackingBoxes(page, groupId, ['Craft supplies', 'Camping gear'], 3)
  if (verified.boxes.length !== 6 || !verified.boxes.some(entry => entry.state === 'closed' && entry.packingBy.length)) throw new Error('Fixture must include six open boxes and Closed presence')
  await page.goto(new URL('/#/home', base).href)
  // Hash navigation alone does not reload the session store after the API
  // fixture writes. Start a fresh app instance with authoritative session data.
  await page.reload()
  const dashboard = page.getByRole('region', { name: 'Home', exact: true })
  await dashboard.waitFor({ state: 'visible' })
  await page.getByText('Loading packing status…', { exact: true }).waitFor({ state: 'hidden' })
  const pill = page.getByRole('button', { name: 'Packing, ' + verified.boxes.length + ' boxes open', exact: true })
  await pill.waitFor({ state: 'visible' })
  const rect = await waitForStableBox(pill)
  const bar = await waitForStableBox(page.locator('main > header.comb-top-bar'))
  if (!rect || !bar || rect.width < 44 || rect.height < 44 || rect.x < bar.x || rect.y < bar.y ||
      rect.x + rect.width > bar.x + bar.width + 1 || rect.y + rect.height > bar.y + bar.height + 1) {
    throw new Error('Packing pill must be a 44px touch target inside the shared top bar')
  }
  await page.screenshot({ path: join(output, 'find-packing-pill-home-mobile.png'), animations: 'disabled', fullPage: false })
  await pill.click()
  const screen = page.getByRole('region', { name: 'Quick packing' })
  await screen.waitFor({ state: 'visible' })
  if (await pill.getAttribute('aria-current') !== 'page') throw new Error('Packing screen must expose the current pill')
  await page.getByText('Loading box contents…', { exact: true }).waitFor({ state: 'hidden' })
  const add = screen.getByRole('button', { name: 'Add item', exact: true })
  const honey = await add.evaluate(element => { const style = getComputedStyle(element); return { background: style.backgroundColor, color: style.color } })
  if (honey.background !== 'rgb(242, 163, 58)' || honey.color !== 'rgb(27, 42, 31)') throw new Error('Add item must be honey with dark text: ' + JSON.stringify(honey))
  await checkActionColour(page, screen.getByRole('button', { name: 'Scan', exact: true }), 'scan')
  await checkActionColour(page, screen.getByRole('button', { name: 'Done with this box', exact: true }), 'primary')
  if (await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)) throw new Error('Packing screen overflows horizontally')
  await page.evaluate(async () => {
    await document.fonts.ready
    await Promise.all(Array.from(document.images, image => image.decode().catch(() => undefined)))
  })
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: join(output, 'find-pack-screen-mobile.png'), animations: 'disabled', fullPage: false })
  const tabMetrics = await checkPackingTabs(screen)
  const more = screen.getByRole('button', { name: /^\+[0-9]+ more$/ })
  if (tabMetrics.count >= verified.boxes.length) throw new Error('Expected hidden phone tabs')
  await more.click()
  const all = page.getByRole('dialog', { name: 'All open boxes' })
  await all.waitFor({ state: 'visible' })
  if (await all.locator('.comb-box-chip').count() !== verified.boxes.length) throw new Error('Expected every fixture box in sheet')
  await page.screenshot({ path: join(output, 'find-pack-all-open-mobile.png'), animations: 'disabled', fullPage: false })
  const closed = all.locator('.comb-box-chip').filter({ has: page.locator('.comb-box-state[data-state="closed"]') })
  await closed.locator('.comb-box-person').waitFor({ state: 'visible' })
  await closed.click()
  await all.waitFor({ state: 'hidden' })
  await page.getByText('Loading box contents…', { exact: true }).waitFor({ state: 'hidden' })
  const selected = screen.getByRole('tab', { selected: true })
  await selected.locator('.comb-pack-tab-lock').waitFor({ state: 'visible' })
  await checkPackingTabs(screen)
  await page.screenshot({ path: join(output, 'find-pack-closed-presence-mobile.png'), animations: 'disabled', fullPage: false })
  await more.click()
  const original = verified.boxes.find(entry => entry.box.id === verified.activeBoxId)
  await all.locator('.comb-box-chip').filter({ hasText: 'Box ' + original.box.number + ' ·' }).click()
  await all.waitFor({ state: 'hidden' })
  await screen.getByRole('button', { name: 'Finish packing', exact: true }).click()
  const finish = page.getByRole('dialog', { name: 'Finish packing' })
  await finish.waitFor({ state: 'visible' })
  if (!await finish.getByRole('checkbox').isChecked()) throw new Error('Close boxes must default to checked')
  await page.screenshot({ path: join(output, 'find-pack-finish-session-mobile.png'), animations: 'disabled', fullPage: false })
  await finish.getByRole('button', { name: 'Close dialog' }).click()
  await screen.getByRole('button', { name: 'Done with this box', exact: true }).click()
  const empty = page.getByRole('dialog', { name: 'Box ' + original.box.number + ' is still empty' })
  await empty.waitFor({ state: 'visible' })
  if (await empty.getByRole('button', { name: 'Print label' }).count()) throw new Error('Empty box must not offer print')
  const keep = empty.getByRole('button', { name: 'Keep packing Box ' + original.box.number })
  const sessionRead = await page.request.get(new URL('/api/boxtrack/v1/groups/' + groupId + '/packing-session', base).href)
  if (!sessionRead.ok() || (await sessionRead.json()).data.boxes.length !== verified.boxes.length) throw new Error('Empty confirmation must leave all boxes open')
  await checkDoneSheetTargets(empty)
  await checkDecorativeImage(empty.locator('.comb-done-empty-art img'), 'empty packing bee')
  await page.screenshot({ path: join(output, 'find-pack-empty-mobile.png'), animations: 'disabled', fullPage: false })
  await keep.click()
  await empty.waitFor({ state: 'hidden' })
  // #242: repeat the real opening/check, not just measurements of an already
  // settled sheet. Slow the first animation to prove the wait is effective.
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  for (let attempt = 0; attempt < 20; attempt++) {
    await screen.getByRole('button', { name: 'Done with this box', exact: true }).click()
    await empty.waitFor({ state: 'visible' })
    if (attempt === 0) {
      await empty.evaluate(element => {
        const animation = element.getAnimations().find(a => a.animationName === 'comb-sheet-enter')
        if (animation) {
          animation.effect.updateTiming({ duration: 2000 })
          animation.currentTime = 0
          animation.play()
        } else {
          // If the runner was busy long enough for the original animation to
          // finish, replay its exact transform with a slower duration.
          element.animate([{ transform: 'translateY(100%)' }, { transform: 'translateY(0)' }], { duration: 2000, easing: 'ease-out' })
        }
      })
    }
    await checkDoneSheetTargets(empty)
    if (await empty.evaluate(element => element.getAnimations().some(a => a.playState === 'running' && Number.isFinite(a.effect?.getComputedTiming().endTime)))) {
      throw new Error('Done sheet was measured during its opening animation')
    }
    await keep.click()
    await empty.waitFor({ state: 'hidden' })
  }
  console.log('PASS #242: 20 fresh Done sheet openings, including a slowed animation')
  // #247: the packing Scan action mounts both the sheet and the scanner in
  // one flush. Visibility alone cannot prove which native dialog is on top.
  await screen.getByRole('button', { name: 'Scan', exact: true }).click()
  const scanner = page.locator('dialog.local-modal[open]').filter({ hasText: 'Scan or enter code' })
  await waitForStableBox(scanner)
  const scannerOnTop = await scanner.evaluate(dialog => {
    const { x, y, width, height } = dialog.getBoundingClientRect()
    const hit = document.elementFromPoint(x + width / 2, y + height / 2)
    return hit !== null && dialog.contains(hit)
  })
  if (!scannerOnTop) throw new Error('Packing scanner must be above the Add item sheet (#247)')
  await page.screenshot({ path: join(output, 'find-pack-scanner-mobile.png'), animations: 'disabled', fullPage: false })
  await scanner.getByRole('button', { name: 'Close dialog', exact: true }).click()
  await scanner.waitFor({ state: 'hidden' })
  const scanSheet = page.getByRole('dialog', { name: 'Add item', exact: true })
  const scanWhat = scanSheet.getByRole('combobox', { name: 'What is it?' })
  await scanWhat.waitFor({ state: 'visible' })
  await page.waitForFunction(() => document.activeElement?.id === 'capture-what')
  // Type without clicking/focusing the field first: closing Scan must have
  // restored real keyboard interaction with the underlying Add item sheet.
  await page.keyboard.type(term)
  if (await scanWhat.inputValue() !== term) throw new Error('Add item sheet must be usable after closing the scanner (#247)')
  await scanSheet.getByRole('button', { name: 'Close dialog', exact: true }).click()
  await scanSheet.waitFor({ state: 'hidden' })
  console.log('PASS #247: packing scanner stacks above Add item and restores field focus')
  await page.route('**/barcodes/*/lookup', route => {
    const code = new URL(route.request().url()).pathname.split('/').at(-2)
    return route.fulfill({ json: { data: { code, source: 'openfoodfacts', cached: false,
      household: { types: [], typeCount: 0, stock: [], stockCount: 0 }, global: [],
      suggestion: { name: 'Sample oats', brand: 'Sample pantry', quantity: '400 g' },
      attribution: { text: 'Open Food Facts', url: 'https://world.openfoodfacts.org/product/' + code, licenseUrl: 'https://opendatacommons.org/licenses/odbl/' },
      attempts: [{ provider: 'openfoodfacts', outcome: 'hit' }],
    }, meta: { requestId: 'synthetic' } } })
  })
  for (const [name, width, height] of [['mobile', 390, 844], ['desktop', 1280, 900]]) {
    await page.setViewportSize({ width, height })
    await screen.getByRole('button', { name: 'Scan', exact: true }).click()
    await page.locator('#selector-code').fill('000999')
    await scanner.getByRole('button', { name: 'Find' }).click()
    const card = scanSheet.locator('.barcode-suggestion')
    await card.waitFor({ state: 'visible' })
    await waitForStableBox(scanSheet)
    await card.scrollIntoViewIfNeeded()
    const create = card.getByRole('button', { name: 'Create item type' })
    // A visible locator can still be outside the viewport or obscured by a
    // sheet transition. Require the screenshot's action to be on-screen.
    await create.click({ trial: true })
    await waitForStableBox(card)
    const shown = await card.evaluate(element => {
      const rect = element.getBoundingClientRect()
      const hit = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2)
      return rect.top >= 0 && rect.bottom <= innerHeight && !!hit && element.contains(hit)
    })
    if (!shown) throw new Error('Packing barcode suggestion must be fully visible')
    await page.screenshot({ path: join(output, 'find-pack-barcode-suggestion-' + name + '.png'), animations: 'disabled' })
    await card.getByRole('button', { name: 'Create item type' }).click()
    const nameInput = scanSheet.locator('#capture-new-name')
    if (await nameInput.inputValue() !== 'Sample oats · Sample pantry · 400 g') throw new Error('Suggestion not prefilled')
    if (!(await nameInput.evaluate(el => document.activeElement === el))) throw new Error('Suggestion name must receive focus')
    await scanSheet.getByRole('button', { name: 'Close dialog', exact: true }).click()
    await scanSheet.waitFor({ state: 'hidden' })
  }
  await page.unroute('**/barcodes/*/lookup')
  await page.setViewportSize({ width: 390, height: 844 })

  await add.click()
  const sheet = page.getByRole('region', { name: 'Quick capture' })
  await sheet.waitFor({ state: 'visible' })
  await sheet.getByRole('button', { name: 'Skip photo', exact: true }).click()
  const what = sheet.getByRole('combobox', { name: 'What is it?' })
  await what.fill(term)
  await what.press('Enter')
  await sheet.getByRole('option').last().waitFor({ state: 'visible' })
  await page.getByText('Finding matches…', { exact: true }).waitFor({ state: 'hidden' })
  await page.screenshot({ path: join(output, 'find-pack-capture-mobile.png'), animations: 'disabled', fullPage: false })
  const rowMenu = screen.getByRole('button', { name: /^More actions for / }).first()
  if (await rowMenu.count() === 0) {
    await sheet.getByRole('option').filter({ hasText: 'add another' }).first().click()
    const saved = page.waitForResponse(response => response.url().endsWith('/placements') && response.request().method() === 'POST' && response.ok())
    await Promise.all([saved, sheet.getByRole('button', { name: 'Save', exact: true }).click()])
  } else await page.getByRole('button', { name: 'Close dialog' }).click()
  await sheet.waitFor({ state: 'hidden' })
  await rowMenu.click()
  await page.getByRole('menu', { name: /^More actions for / }).waitFor({ state: 'visible' })
  await page.screenshot({ path: join(output, 'find-pack-row-actions-mobile.png'), animations: 'disabled', fullPage: false })
  await page.getByRole('button', { name: 'Close dialog' }).click()
  await screen.getByRole('button', { name: 'Done with this box', exact: true }).click()
  const summary = page.getByRole('dialog', { name: 'Box ' + original.box.number + ' is packed!' })
  await summary.waitFor({ state: 'visible' })
  await checkActionColour(page, summary.getByRole('button', { name: 'Print label', exact: true }), 'primary')
  await checkActionColour(page, summary.getByRole('button', { name: 'Place it', exact: true }), 'scan')
  const next = summary.getByRole('button', { name: /^Next: Box / })
  await next.waitFor({ state: 'visible' })
  await checkDoneSheetTargets(summary)
  await checkDecorativeImage(summary.locator('.comb-done-packed-art img'), 'packed celebration bee')
  await page.screenshot({ path: join(output, 'find-pack-finish-mobile.png'), animations: 'disabled', fullPage: false })
  await page.screenshot({ path: join(output, 'find-pack-done-mobile.png'), animations: 'disabled', fullPage: false })
  await next.click()
  await screen.getByRole('button', { name: 'Finish packing', exact: true }).click()
  await page.getByRole('button', { name: 'Finish session', exact: true }).click()
  await screen.waitFor({ state: 'hidden' })
  console.log('Captured packing flow and top bar pill (phone)')
}

// Read-only synthetic histories, isolated from the preceding real packing flow.
// Exercise hover/focus and a real touchscreen tap, not just screenshots of
// empty lists. The synthetic addition IDs are never used for writes.
async function captureDateHistory(page, groupId, name) {
  const api = '/api/boxtrack/v1/groups/' + groupId
  const boxResponse = await page.request.post(new URL(api + '/containers', base).href, {
    data: { label: 'Date display sample', locationId: null },
    headers: { Origin: base.origin, 'X-CSRF': '1', 'Idempotency-Key': 'visual-date-history-' + name },
  })
  if (!boxResponse.ok()) throw new Error('Could not create date history fixture box')
  const box = (await boxResponse.json()).data
  const itemsResponse = await page.request.get(new URL(api + '/catalogue-items', base).href)
  if (!itemsResponse.ok()) throw new Error('Could not read date history fixture items')
  const item = (await itemsResponse.json()).data[0]
  if (!item) throw new Error('Expected a synthetic item type')
  const dates = await page.evaluate(() => [0, 1, 3, 8].map(age => {
    const date = new Date()
    date.setDate(date.getDate() - age)
    if (age) date.setHours(14, 5, 0, 0)
    else date.setHours(0, 0, 0, 0)
    return date.toISOString()
  }))
  const activityURL = new RegExp('/containers/' + box.id + '/activity\\?')
  const additionsURL = /\/packing-continuation\/[^/]+\/additions\?/
  const rows = [
    { kind: 'physical_confirm', occurredAt: dates[0] },
    { kind: 'move', occurredAt: dates[1] },
    { kind: 'metadata_changed', occurredAt: dates[2] },
    { kind: 'created', occurredAt: dates[3] },
  ]
  const fixtureRows = rows.map((row, index) => ({
    id: '018f0000-0000-7000-8000-00000000000' + index,
    kind: 'acquire', itemId: item.id, itemName: 'Sample cable', itemCategory: item.category ?? null,
    containerId: box.id, quantity: index + 1, occurredAt: row.occurredAt, undoneAt: index === 1 ? dates[0] : null,
  }))
  const intercept = data => async route => {
    if (route.request().method() !== 'GET') return route.continue()
    const response = await route.fetch()
    if (!response.ok()) return route.fulfill({ response })
    const json = await response.json()
    return route.fulfill({ response, json: { ...json, data, meta: { ...json.meta, totalCount: data.length } } })
  }
  await page.route(activityURL, intercept(rows))
  await page.route(additionsURL, intercept(fixtureRows))
  try {
    await page.goto(new URL('/#/groups/' + groupId + '/boxes/' + box.id, base).href)
    const detail = page.getByRole('region', { name: 'Selected box details' })
    await detail.getByRole('button', { name: 'Activity', exact: true }).click()
    const history = page.getByRole('region', { name: 'Box activity' })
    const recent = history.getByRole('button', { name: /^3 days ago, / })
    await recent.waitFor({ state: 'visible' })
    if (await history.locator('time').count() !== 4) throw new Error('Missing box history dates')
    await history.evaluate(el => el.scrollIntoView({ block: 'center' }))
    await page.screenshot({ path: join(output, 'find-date-box-history-' + name + '.png'), animations: 'disabled' })
    const label = await recent.getAttribute('aria-label')
    const actual = label.slice('3 days ago, '.length)
    if (name === 'desktop') {
      await recent.hover()
      await recent.locator('[role="tooltip"]').waitFor({ state: 'visible' })
      if (await recent.locator('[role="tooltip"]').textContent() !== actual) throw new Error('Incorrect date tooltip')
      await page.screenshot({ path: join(output, 'find-date-tooltip-desktop.png'), animations: 'disabled' })
      await page.mouse.move(0, 0)
      await recent.focus()
      await recent.locator('[role="tooltip"]').waitFor({ state: 'visible' })
      await recent.press('Enter')
    } else {
      await recent.tap()
    }
    const toggled = history.getByRole('button', { name: actual + ', 3 days ago', exact: true })
    await toggled.waitFor({ state: 'visible' })
    if (name === 'mobile') {
      await page.screenshot({ path: join(output, 'find-date-tapped-mobile.png'), animations: 'disabled' })
      await toggled.tap()
    } else await toggled.press('Space')
    await recent.waitFor({ state: 'visible' })
    await detail.getByRole('button', { name: 'Add items to box', exact: true }).click()
    const screen = page.getByRole('region', { name: 'Quick packing' })
    const packingHistory = screen.locator('details[aria-label="Packing additions"]')
    await packingHistory.locator('summary').click()
    await packingHistory.getByRole('button', { name: /^3 days ago, / }).waitFor({ state: 'visible' })
    if (await packingHistory.locator('time').count() !== 5) throw new Error('Missing packing or undo date')
    await packingHistory.evaluate(el => el.scrollIntoView({ block: 'center' }))
    if (await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)) throw new Error('Date history overflows: ' + name)
    await page.screenshot({ path: join(output, 'find-date-packing-session-' + name + '.png'), animations: 'disabled' })
    // Discard intercepted data before ending the genuine, empty session.
    await page.unroute(additionsURL)
    await screen.getByRole('button', { name: 'Finish packing', exact: true }).click()
    await page.getByRole('checkbox', { name: /^Close these / }).uncheck()
    await page.getByRole('button', { name: 'Finish session', exact: true }).click()
    await screen.waitFor({ state: 'hidden' })
  } finally {
    await page.unroute(activityURL)
    await page.unroute(additionsURL)
  }
}

// Automated WCAG checks complement rather than replace manual assessment of
// the photographic background, keyboard order and all other UI states.
const auditResults = []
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
      const signIn = page.getByRole('button', { name: 'Sign in', exact: true })
      if (name === 'desktop') await checkActionColour(page, signIn, 'primary')
      await signIn.click()
      await page.getByRole('navigation', { name: 'Main navigation' }).waitFor({ state: 'visible' })
      if (name === 'desktop' && process.env.BOXTRACK_VISUAL_EXERCISE_FIXTURE === '1') await exerciseFixture(page)
      await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Home', exact: true }).click()
      const dashboard = page.getByRole('region', { name: 'Home', exact: true })
      await dashboard.waitFor({ state: 'visible' })
      await page.getByText('Loading recent activity…', { exact: true }).waitFor({ state: 'hidden' })
      await page.getByText('Loading packing status…', { exact: true }).waitFor({ state: 'hidden' })
      if (await dashboard.getByRole('alert').count()) throw new Error('Fixture dashboard reported a loading error.')
      await page.evaluate(async () => {
        await document.fonts.ready
        if (!document.fonts.check('600 16px Inter') || ![...document.fonts].some(font => font.family === 'Inter' && font.status === 'loaded')) throw new Error('Self-hosted Inter failed to load')
        await Promise.all(Array.from(document.images, image => image.decode().catch(() => undefined)))
      })
      const hero = dashboard.locator('.comb-home-greeting')
      await checkDecorativeImage(hero.locator('.comb-home-bee'), 'Home greeting bee')
      if (await dashboard.locator('.comb-home-actions').count()) throw new Error('Old Home tiles must not be duplicated')
      const heroContrast = await hero.evaluate(node => {
        const luminance = rgb => rgb.map(n => {
          const s = n / 255
          return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
        }).reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0)
        const rgba = color => color.match(/[\d.]+/g).map(Number)
        const background = rgba(getComputedStyle(node).backgroundColor).slice(0, 3)
        return [...node.querySelectorAll('h2, .comb-greeting-time, button')].map(element => {
          const style = getComputedStyle(element)
          const own = rgba(style.backgroundColor)
          const alpha = own[3] ?? 1
          const composite = background.map((n, i) => n * (1 - alpha) + own[i] * alpha)
          const foreground = luminance(rgba(style.color).slice(0, 3)), back = luminance(composite)
          const rect = element.getBoundingClientRect()
          return { label: element.textContent, ratio: (Math.max(foreground, back) + 0.05) / (Math.min(foreground, back) + 0.05),
            target: element.tagName !== 'BUTTON' || rect.width >= 44 && rect.height >= 44 }
        })
      })
      if (heroContrast.some(result => result.ratio < 4.5 || !result.target)) {
        throw new Error('Home greeting requires >=4.5:1 contrast and 44px targets: ' + JSON.stringify(heroContrast))
      }
      if (process.env.BOXTRACK_VISUAL_EXERCISE_FIXTURE === '1') {
        await page.locator('.comb-top-bar .comb-packing-pill').waitFor({ state: 'visible' })
        await hero.getByRole('button', { name: /boxes packing/ }).waitFor({ state: 'visible' })
        await dashboard.getByRole('region', { name: 'Recent activity' }).waitFor({ state: 'visible' })
        const places = dashboard.getByRole('region', { name: 'Your places' })
        await places.waitFor({ state: 'visible' })
        const cards = places.locator('.comb-place-card')
        const count = await cards.count()
        if (count < 3 || count > 5) throw new Error('Expected three to five synthetic top-level places')
        const photos = places.locator('.comb-place-art img')
        if (await photos.count() < 2) throw new Error('Synthetic places must include room art')
        for (const photo of await photos.all()) {
          if (!await photo.evaluate(async image => { await image.decode(); return image.alt === '' && image.naturalWidth > 0 })) throw new Error('Place art must be loaded and decorative')
        }
        const geometry = await places.locator('.comb-places-row').evaluate(row => ({
          scroll: row.scrollWidth, width: row.clientWidth, snap: getComputedStyle(row).scrollSnapType,
          targets: [...row.querySelectorAll('button')].every(button => button.getBoundingClientRect().height >= 44 && button.getBoundingClientRect().width >= 44),
        }))
        if (!geometry.targets || (name === 'mobile' && (geometry.snap !== 'x mandatory' || geometry.scroll <= geometry.width)) ||
            (name === 'desktop' && geometry.scroll > geometry.width + 1)) throw new Error('Places layout mismatch: ' + JSON.stringify(geometry))
      }
      // Exercise keyboard disclosure and focus restoration without signing out.
      const account = page.getByRole('button', { name: 'Account options' })
      await account.focus()
      await page.keyboard.press('Enter')
      await page.getByRole('button', { name: 'Sign out', exact: true }).waitFor({ state: 'visible' })
      if (await account.getAttribute('aria-expanded') !== 'true') throw new Error('Account disclosure did not expand')
      await page.keyboard.press('Escape')
      if (await account.getAttribute('aria-expanded') !== 'false') throw new Error('Escape did not close account disclosure')
      if (!(await account.evaluate(element => element === document.activeElement))) throw new Error('Account focus was not restored')
      const focus = await account.evaluate(element => {
        const style = getComputedStyle(element)
        return element.matches(':focus-visible') && style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) >= 2
      })
      if (!focus) throw new Error('Account keyboard focus indicator is missing')
      let homeSearchFocus
      if (name === 'desktop') {
        if (await page.locator('.comb-top-search').evaluate(el => el.getBoundingClientRect().width) > 561) throw new Error('Desktop shared search exceeds 560px')
        await page.getByRole('searchbox', { name: 'Search your inventory' }).waitFor({ state: 'visible' })
        await page.getByRole('button', { name: 'Scan label or barcode' }).waitFor({ state: 'visible' })
        homeSearchFocus = await checkSearchFocus(page)
        await page.evaluate(await readFile(require.resolve('axe-core/axe.min.js'), 'utf8'))
        const focusAudit = await page.evaluate(async () => {
          const result = await window.axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] } })
          return { violations: result.violations.map(({ id, nodes }) => ({ id, nodes: nodes.map(({ target, failureSummary }) => ({ target, failureSummary })) })),
            incomplete: result.incomplete.map(({ id }) => id) }
        })
        auditResults.push({ viewport: 'home-focus-desktop', width, height, homeSearchFocus, ...focusAudit })
        await page.screenshot({ path: join(output, 'find-home-desktop-focus.png'), animations: 'disabled', fullPage: false })
        await page.getByRole('searchbox', { name: 'Search your inventory' }).blur()
      } else {
        const search = page.getByRole('searchbox', { name: 'Search your inventory' })
        const toggle = page.getByRole('button', { name: 'Open search', exact: true })
        if (await search.isVisible()) throw new Error('Phone Home must start with collapsed search')
        const size = await waitForStableBox(toggle)
        if (!size || size.width < 44 || size.height < 44) throw new Error('Phone search requires a 44px touch target')
        await toggle.click()
        await search.waitFor({ state: 'visible' })
        await page.waitForFunction(() => document.activeElement?.id === 'modern-search')
        homeSearchFocus = await checkSearchFocus(page)
        await page.screenshot({ path: join(output, 'find-home-mobile-search-expanded.png'), animations: 'disabled', fullPage: false })
        await page.keyboard.press('Escape')
        await search.waitFor({ state: 'hidden' })
        if (!(await toggle.evaluate(element => element === document.activeElement))) throw new Error('Escape must return focus to search toggle')
        await toggle.click()
        await page.getByRole('button', { name: 'Close search', exact: true }).click()
        await search.waitFor({ state: 'hidden' })
        if (!(await toggle.evaluate(element => element === document.activeElement))) throw new Error('Close must return focus to search toggle')
        await toggle.blur()
      }
      // Remove the test-only focus ring before capturing the resting layout.
      await account.evaluate(element => element.blur())
      // One navigation landmark; five phone actions, seven sidebar destinations.
      const navigation = page.getByRole('navigation', { name: 'Main navigation' })
      const expectedNav = name === 'mobile' ? ['Home', 'Find', 'Scan', 'Pack', 'More'] : ['Home', 'Find', 'Pack', 'Locations', 'Items', 'Labels', 'Settings']
      if (await navigation.count() !== 1 || JSON.stringify((await navigation.getByRole('button').allTextContents()).map(text => text.trim())) !== JSON.stringify(expectedNav)) {
        throw new Error('Unexpected navigation destinations or order')
      }
      if (await navigation.getByRole('button', { name: 'Home', exact: true }).getAttribute('aria-current') !== 'page') {
        throw new Error('Home navigation state is not exposed')
      }
      const navGeometry = () => navigation.evaluate(element => {
        const rect = element.getBoundingClientRect()
        return { top: rect.top, bottom: rect.bottom, right: rect.right, position: getComputedStyle(element).position, viewport: window.innerHeight }
      })
      let mobileClearance
      if (name === 'mobile') {
        await page.evaluate(() => window.scrollTo(0, 0))
        await page.screenshot({ path: join(output, 'find-home-mobile-viewport.png'), animations: 'disabled', fullPage: false })
        const first = await navGeometry()
        if (first.position !== 'fixed' || Math.abs(first.bottom - first.viewport) > 1 || first.top < first.viewport - 100) {
          throw new Error('Mobile navigation must be fixed at the bottom of the viewport')
        }
        await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
        const scrolled = await navGeometry()
        if (Math.abs(scrolled.top - first.top) > 1 || Math.abs(scrolled.bottom - first.bottom) > 1) {
          throw new Error('Mobile navigation moved with scrolling content')
        }
        const contentEnd = await dashboard.evaluate(element => element.getBoundingClientRect().bottom)
        if (contentEnd > scrolled.top - 8) throw new Error('Mobile tab bar obscures the end of the dashboard')
        mobileClearance = await dashboard.evaluate(element => {
          const nav = document.querySelector('nav[aria-label="Main navigation"]')
          const main = element.closest('.main')
          const lastCard = [...element.querySelectorAll('.comb-home-greeting, .comb-home-places, .comb-home-recents, .comb-workspace-shortcut')].at(-1)
          const bar = nav.getBoundingClientRect()
          // The actual bar height already includes the safe-area inset. Also
          // protect content from the raised centre Scan button.
          const raisedTop = Math.min(bar.top, ...[...nav.querySelectorAll('button')].map(button => button.getBoundingClientRect().top))
          const lastBottom = lastCard.getBoundingClientRect().bottom
          const padding = parseFloat(getComputedStyle(main).paddingBottom)
          return { lastBottom, barTop: bar.top, raisedTop, barHeight: bar.height, padding,
            clearance: raisedTop - lastBottom,
            scrollRemaining: document.scrollingElement.scrollHeight - document.scrollingElement.clientHeight - document.scrollingElement.scrollTop }
        })
        if (mobileClearance.padding < mobileClearance.barHeight || mobileClearance.clearance < 0 || Math.abs(mobileClearance.scrollRemaining) > 1) {
          throw new Error('Last Home card must clear fixed bar at the bottom: ' + JSON.stringify(mobileClearance))
        }
        console.log('Verified Home phone clearance: ' + JSON.stringify(mobileClearance))
        await page.screenshot({ path: join(output, 'find-mobile-scrolled.png'), animations: 'disabled', fullPage: false })
        await page.screenshot({ path: join(output, 'find-home-mobile-bottom.png'), animations: 'disabled', fullPage: false })
        await page.evaluate(() => window.scrollTo(0, 0))
      } else {
        const desktop = await navGeometry()
        const mainLeft = await page.locator('.local-shell .main').evaluate(element => element.getBoundingClientRect().left)
        if (desktop.position === 'fixed' || desktop.right > mainLeft) throw new Error('Desktop navigation must stay in the sidebar')
      }
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
      if (overflow) throw new Error(name + ': page overflows horizontally')
      await page.screenshot({ path: join(output, 'find-home-' + name + '.png'), animations: 'disabled', fullPage: false })
      if (name === 'mobile') await page.screenshot({ path: join(output, 'find-mobile-full.png'), animations: 'disabled', fullPage: true })
      // Execute the locally installed audit in Playwright's evaluation world.
      // The application's CSP remains enabled, including during screenshots.
      // Avoid an inline <script> element, which script-src 'self' correctly blocks.
      if (name !== 'desktop') await page.evaluate(await readFile(require.resolve('axe-core/axe.min.js'), 'utf8'))
      const audit = await page.evaluate(async () => {
        const result = await window.axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] } })
        const summarize = ({ id, impact, description, nodes }) => ({ id, impact, description, nodes: nodes.map(({ target, failureSummary }) => ({ target, failureSummary })) })
        return { violations: result.violations.map(summarize), incomplete: result.incomplete.map(summarize), passedRules: result.passes.map(rule => rule.id) }
      })
      auditResults.push({ viewport: name, width, height, heroContrast, homeSearchFocus, mobileClearance, ...audit })
      console.log('Captured Home ' + name + ' ' + width + '×' + height + '; axe violations: ' + audit.violations.length + ', manual checks: ' + audit.incomplete.length)
      await navigation.getByRole('button', { name: 'Find', exact: true }).click()
      const search = page.getByRole('searchbox', { name: 'Search your inventory' })
      await search.waitFor({ state: 'visible' })
      await page.waitForFunction(() => document.activeElement?.id === 'modern-search')
      if (await dashboard.isVisible()) throw new Error('Find must not duplicate Home')
      const landing = page.getByRole('region', { name: 'Find landing' })
      await landing.getByRole('heading', { name: 'Find anything', exact: true }).waitFor({ state: 'visible' })
      if (await page.getByRole('heading', { level: 1 }).count() !== 1 ||
          await page.getByRole('heading', { level: 1, name: 'Find', exact: true }).count() !== 1) throw new Error('Find requires exactly one h1')
      await checkDecorativeImage(landing.locator('.comb-find-intro img'), 'Find landing bee')
      const scanCode = landing.getByRole('button', { name: 'Scan a code', exact: true })
      if (name === 'desktop') await checkActionColour(page, scanCode, 'scan')
      if (process.env.BOXTRACK_VISUAL_EXERCISE_FIXTURE === '1') {
        const recent = landing.getByRole('region', { name: 'Recent activity' })
        await recent.getByRole('heading', { name: 'Recently viewed' }).waitFor({ state: 'visible' })
        const rows = await recent.locator('.comb-home-recents li').count()
        if (rows !== 5) throw new Error('Expected five synthetic recent records in Find')
        const places = landing.getByRole('region', { name: 'Browse by place' })
        await places.waitFor({ state: 'visible' })
        if (await places.locator('.comb-place-card').count() < 3) throw new Error('Expected synthetic Find place cards')
        await page.evaluate(async () => {
          await Promise.all(Array.from(document.images, image => image.decode().catch(() => undefined)))
        })
      }
      const findTargets = await landing.getByRole('button').evaluateAll(buttons => buttons.every(button => {
        const rect = button.getBoundingClientRect()
        return rect.width >= 44 && rect.height >= 44
      }))
      if (!findTargets || await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)) throw new Error('Find landing requires 44px targets without horizontal overflow')
      const searchFocus = await checkSearchFocus(page)
      const findAudit = await page.evaluate(async () => {
        const result = await window.axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] } })
        return { violations: result.violations.map(({ id, nodes }) => ({ id, nodes: nodes.map(({ target, failureSummary }) => ({ target, failureSummary })) })),
          incomplete: result.incomplete.map(({ id }) => id) }
      })
      auditResults.push({ viewport: 'find-focus-' + name, width, height, searchFocus, ...findAudit })
      await page.screenshot({ path: join(output, 'find-' + name + '.png'), animations: 'disabled', fullPage: false })
      await search.blur()
      await page.evaluate(() => window.scrollTo(0, 0))
      // Capture real mobile viewports rather than a stitched full-page image
      // where the fixed bottom navigation would cover the place-card strip.
      await page.screenshot({ path: join(output, 'find-landing-' + name + '.png'), animations: 'disabled', fullPage: name === 'desktop' })
      if (name === 'mobile') {
        await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
        const clearance = await landing.evaluate(element => {
          const nav = document.querySelector('nav[aria-label="Main navigation"]')
          const raisedTop = Math.min(nav.getBoundingClientRect().top, ...[...nav.querySelectorAll('button')].map(button => button.getBoundingClientRect().top))
          return raisedTop - element.getBoundingClientRect().bottom
        })
        if (clearance < 0) throw new Error('Last Find landing card must clear the fixed bottom navigation')
        await page.screenshot({ path: join(output, 'find-landing-mobile-bottom.png'), animations: 'disabled', fullPage: false })
        await page.evaluate(() => window.scrollTo(0, 0))
      }
      await navigation.getByRole('button', { name: 'Pack', exact: true }).click()
      await page.getByRole('region', { name: 'Inventory boxes' }).waitFor({ state: 'visible' })
      if (await page.getByRole('heading', { level: 1 }).count() !== 1 ||
          await page.getByRole('heading', { level: 1, name: 'Pack', exact: true }).count() !== 1) throw new Error('Pack requires exactly one h1')
      if (await page.locator('#modern-search').getAttribute('placeholder') !== 'Search boxes') throw new Error('Pack must retain box search')
      await page.evaluate(() => window.scrollTo(0, 0))
      await page.screenshot({ path: join(output, 'find-pack-' + name + '.png'), animations: 'disabled', fullPage: false })
      if (name === 'desktop' && process.env.BOXTRACK_VISUAL_EXERCISE_FIXTURE === '1') await captureCreateBox(page)
      if (process.env.BOXTRACK_VISUAL_EXERCISE_FIXTURE === '1') {
        const session = await page.request.get(new URL('/api/local-auth/v1/session', base).href)
        const { groupId } = await session.json()
        await page.goto(new URL('/#/groups/' + groupId + '/stock-view/all', base).href)
        const stock = page.getByRole('region', { name: 'Recorded stock' })
        await stock.getByRole('heading', { name: 'Stock records', exact: true }).waitFor({ state: 'visible' })
        if (name === 'desktop') {
          await checkActionColour(page, stock.getByRole('button', { name: 'Apply filters', exact: true }), 'primary')
          await checkActionColour(page, stock.getByRole('button', { name: 'Scan stock code', exact: true }), 'scan')
        }
        await page.evaluate(() => window.scrollTo(0, 0))
        await page.screenshot({ path: join(output, 'stock-view-' + name + '.png'), animations: 'disabled', fullPage: false })
        await stock.getByRole('button', { name: 'Expiring by date', exact: true }).click()
        await stock.getByLabel('Expiry on or before', { exact: true }).fill('2027-06-01')
        const filtered = page.waitForResponse(response => response.url().includes('/stock?') && response.url().includes('expiresBy=2027-06-01') && response.ok())
        await Promise.all([filtered, stock.getByRole('button', { name: 'Apply filters', exact: true }).click()])
        await stock.getByRole('heading', { name: 'Stock records', exact: true }).waitFor({ state: 'visible' })
        if (!page.url().includes('expiresBy=2027-06-01')) throw new Error('Stock filter not reflected in shareable URL')
        if (await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)) throw new Error(name + ': stock view overflows horizontally')
        await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
        if (name === 'mobile') {
          const clearance = await stock.evaluate(element => document.querySelector('nav[aria-label="Main navigation"]').getBoundingClientRect().top - element.getBoundingClientRect().bottom)
          if (clearance < 8) throw new Error('Mobile navigation obscures stock content')
        }
        await page.evaluate(() => window.scrollTo(0, 0))
        await page.evaluate(await readFile(require.resolve('axe-core/axe.min.js'), 'utf8'))
        const result = await page.evaluate(async () => {
          const audit = await window.axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] } })
          return { violations: audit.violations.map(({ id, nodes }) => ({ id, nodes: nodes.map(({ target, failureSummary }) => ({ target, failureSummary })) })),
            incomplete: audit.incomplete.map(({ id }) => id) }
        })
        auditResults.push({ viewport: 'stock-' + name, width, height, ...result })
        await page.screenshot({ path: join(output, 'stock-filtered-' + name + '.png'), animations: 'disabled', fullPage: false })
        // #254: real item-page read, shareable filter, desktop popover and phone sheet.
        // The runtime is an isolated synthetic fixture; select one current stock record.
        const allStock = await page.request.get(new URL('/api/boxtrack/v1/groups/' + groupId + '/stock?pageSize=50', base).href)
        const sample = (await allStock.json()).data?.find(row => !row.details.assetId && Number.isSafeInteger(row.details.quantity) && row.details.quantity > 0)
        if (!allStock.ok() || !sample) throw new Error('Expected current synthetic stock for item filter screenshots')
        // Mark the full quantity on the isolated synthetic fixture, exercise both
        // marker colours, then restore its original intended use before packing.
        const purpose = name === 'desktop' ? 'sale' : 'household'
        const originalPurpose = sample.details.purpose
        const detailUrl = new URL('/api/boxtrack/v1/groups/' + groupId + '/placements/' + sample.details.placementId + '/stock-details', base).href
        let version = sample.details.version
        async function allocate(nextPurpose) {
          const response = await page.request.patch(detailUrl, {
            headers: { Origin: new URL(base).origin, 'X-CSRF': '1', 'If-Match': '"' + version + '"' },
            data: { action: 'allocate', quantity: sample.details.quantity, purpose: nextPurpose },
          })
          if (!response.ok()) throw new Error('Synthetic allocation failed: ' + response.status())
          const { data } = await response.json()
          if (data.placementId !== sample.details.placementId || data.purpose !== nextPurpose || data.quantity !== sample.details.quantity)
            throw new Error('Unexpected synthetic allocation result')
          version = data.version
        }
        if (originalPurpose !== purpose) await allocate(purpose)
        const useName = purpose === 'sale' ? 'For sale' : 'Household'
        const itemPath = '/#/groups/' + groupId + '/items/' + sample.match.item.id
        const detailReads = []
        const trackDetailRead = request => {
          if (request.method() === 'GET' && new URL(request.url()).pathname.endsWith('/stock-details')) detailReads.push(request.url())
        }
        page.on('request', trackDetailRead)
        const itemPlacements = response => response.ok() && new URL(response.url()).pathname.endsWith('/catalogue-items/' + sample.match.item.id + '/placements')
        const [placementResponse] = await Promise.all([
          page.waitForResponse(itemPlacements),
          page.goto(new URL(itemPath, base).href),
        ])
        const placementRows = (await placementResponse.json()).data
        if (placementRows.find(row => row.placement.id === sample.details.placementId)?.purpose !== purpose)
          throw new Error('Item placement response missing top-level purpose')
        const itemStock = page.getByRole('region', { name: 'Item stock places' })
        const filter = itemStock.getByRole('button', { name: 'Filter', exact: true })
        await itemStock.locator('.item-use-pill').filter({ hasText: useName }).first().waitFor()
        await itemStock.getByRole('heading', { name: 'Where it is stored' }).evaluate(el => el.scrollIntoView({ block: 'start' }))
        await page.screenshot({ path: join(output, 'stock-item-unfiltered-' + name + '.png'), animations: 'disabled', fullPage: false })
        await filter.click()
        const filterPanel = page.getByRole('dialog', { name: 'Filter stock' })
        await filterPanel.waitFor({ state: 'visible' })
        const panelTag = await filterPanel.evaluate(el => el.tagName)
        if (panelTag !== (name === 'mobile' ? 'DIALOG' : 'DIV')) throw new Error('Wrong item filter surface: ' + name)
        const response = page.waitForResponse(r => r.url().includes('/stock?') && r.url().includes('purpose=' + purpose) && r.ok())
        const [filteredResponse] = await Promise.all([response, filterPanel.getByLabel('Use', { exact: true }).selectOption(purpose)])
        const filteredRows = (await filteredResponse.json()).data
        if (!filteredRows.some(row => row.match.placement.id === sample.details.placementId) ||
            filteredRows.some(row => row.match.purpose !== purpose || row.match.purpose !== row.details.purpose))
          throw new Error('Filtered stock response missing or inconsistent top-level purpose')
        await itemStock.getByText('Current stock only', { exact: true }).waitFor()
        await itemStock.locator('.item-stock-row').first().waitFor()
        const panelBounds = await waitForStableBox(filterPanel)
        const viewport = page.viewportSize()
        if (!panelBounds || !viewport || panelBounds.y < -1 || panelBounds.y + panelBounds.height > viewport.height + 1)
          throw new Error('Item filter panel extends outside viewport: ' + name)
        await page.screenshot({ path: join(output, 'stock-item-filter-panel-' + name + '.png'), animations: 'disabled', fullPage: false })
        await page.keyboard.press('Escape')
        await filterPanel.waitFor({ state: 'hidden' })
        if (await filter.evaluate(el => document.activeElement === el) !== true) throw new Error('Item filter focus not restored')
        await itemStock.locator('.item-stock-row').first().waitFor()
        if (!page.url().includes('purpose=' + purpose)) throw new Error('Item filter missing from URL')
        if (await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)) throw new Error(name + ': item stock filter overflows')
        await itemStock.getByRole('heading', { name: 'Where it is stored' }).evaluate(el => el.scrollIntoView({ block: 'start' }))
        await page.screenshot({ path: join(output, 'stock-item-filtered-' + name + '.png'), animations: 'disabled', fullPage: false })
        if (!await itemStock.locator('.item-use-pill').filter({ hasText: useName }).count()) throw new Error('Wrong row use marker')
        await Promise.all([
          page.waitForResponse(itemPlacements),
          itemStock.getByRole('button', { name: 'Remove filter: ' + useName, exact: true }).click(),
        ])
        await itemStock.getByText('Current stock only', { exact: true }).waitFor({ state: 'hidden' })
        await itemStock.locator('.item-use-pill').filter({ hasText: useName }).first().waitFor()
        if (page.url().includes('purpose=')) throw new Error('Item filter still in URL after removal')
        page.off('request', trackDetailRead)
        if (detailReads.length) throw new Error('Item stock list made per-row stock-details reads: ' + detailReads.length)
        if (originalPurpose !== purpose) await allocate(originalPurpose)
        await captureTypeEditors(page, groupId, name)
        await captureStockDetails(page, groupId, name)
        if (name === 'mobile') await capturePacking(page)
      }
    } finally {
      await context.close()
    }
  }
  // Run the new, independently authenticated purchase scenarios AFTER both
  // existing viewport flows. Their extra fixture boxes/items, stock writes
  // and navigation must not influence the packing scenario's starting state.
  if (process.env.BOXTRACK_VISUAL_EXERCISE_FIXTURE === '1') {
    const dateSessions = new Map()
    for (const [name, width, height] of [['desktop', 1440, 900], ['mobile', 390, 844]]) {
      const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1, ignoreHTTPSErrors: true })
      try {
        const page = await context.newPage()
        await page.goto(base.href)
        await page.getByLabel('Username', { exact: true }).fill(username)
        await page.getByLabel('Password', { exact: true }).fill(password)
        await page.getByRole('button', { name: 'Sign in', exact: true }).click()
        await page.getByRole('navigation', { name: 'Main navigation' }).waitFor({ state: 'visible' })
        const session = await page.request.get(new URL('/api/local-auth/v1/session', base).href)
        if (!session.ok()) throw new Error('Could not read purchase scenario session')
        const { groupId } = await session.json()
        await capturePurchaseOverlay(page, groupId, name)
        console.log('Verified purchase and warranty overlay (' + name + ')')
        await captureSettings(page, groupId, name)
        console.log('Verified Settings shell (' + name + ')')
        // Reuse this disposable authenticated session in memory; extra fresh
        // sign-ins can exhaust the local authentication rate limit.
        dateSessions.set(name, await context.storageState())
      } finally {
        await context.close()
      }
    }
    for (const [name, width, height] of [['desktop', 1440, 900], ['mobile', 390, 844]]) {
      const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1,
        ignoreHTTPSErrors: true, timezoneId: 'America/Vancouver', hasTouch: name === 'mobile', storageState: dateSessions.get(name) })
      try {
        const page = await context.newPage()
        await page.goto(base.href)
        await page.getByRole('navigation', { name: 'Main navigation' }).waitFor({ state: 'visible' })
        const session = await page.request.get(new URL('/api/local-auth/v1/session', base).href)
        if (!session.ok()) throw new Error('Could not reuse date scenario session')
        await captureDateHistory(page, (await session.json()).groupId, name)
        console.log('Verified shared date histories (' + name + ')')
      } finally { await context.close() }
    }
  }
} finally {
  await browser.close()
  await writeFile(join(output, 'find-accessibility.json'), JSON.stringify(auditResults, null, 2) + '\n')
}
if (auditResults.some(result => result.violations.length)) throw new Error('Find accessibility violations; review find-accessibility.json')



