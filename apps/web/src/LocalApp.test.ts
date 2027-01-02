import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest'
import LocalApp from './LocalApp.vue'
import LocalCameraScanner from './components/LocalCameraScanner.vue'
import { settingsFixture } from './settingsFixtures'
import { labelCode } from './labelCode'
import { roomGallery, rankedRoomGallery } from './roomGallery'
import { createLocalApi, type LocalInventory, type LocalSession } from './localApi'

const session: LocalSession = {
  accountId: '018f0000-0000-7000-8000-000000000001',
  groupId: '018f0000-0000-7000-8000-000000000002',
  username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200,
}
const room: LocalInventory['Location'] = {
  id: '018f0000-0000-7000-8000-000000000003', groupId: session.groupId,
  version: 1, name: 'Garage shelf', parentId: null,
}
const box: LocalInventory['Container'] = {
  id: '018f0000-0000-7000-8000-000000000004', groupId: session.groupId,
  number: 42, version: 1, label: 'Camping tote', description: 'Unsorted supplies',
  locationId: room.id, moveStatus: null, containerType: 'Plastic tote', size: 'large',
  bodyColor: 'black', lidColor: 'yellow', storedFor: 'Family', qrStatus: 'unlabelled', contentsStatus: 'unknown',
}
const item: LocalInventory['CatalogueItem'] = {
  id: '018f0000-0000-7000-8000-000000000005', groupId: session.groupId,
  version: 1, name: 'Lantern', upc: null, category: null,
}
const placement: LocalInventory['Placement'] = {
  id: '018f0000-0000-7000-8000-000000000006', groupId: session.groupId,
  version: 1, itemId: item.id, containerId: box.id, locationId: null,
  locationNote: null, quantity: 2, notes: null,
}
const base = '/api/boxtrack/v1/groups/' + session.groupId
const settingsRoot = '#/groups/' + session.groupId + '/settings'
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), {
  status, headers: { 'Content-Type': 'application/json' },
})
function page<T>(data: T[], url: URL, totalCount = data.length) {
  return { data, meta: { requestId: 'fixture', page: Number(url.searchParams.get('page') ?? 1),
    pageSize: Number(url.searchParams.get('pageSize') ?? 50), totalCount } }
}
function fixture() {
  let individualPlacement = false
  let groupedIdentification = false
  let isolatedUnit: LocalInventory['PlacementAssetState'] | null = null
  const isolatedId = '018f0000-0000-7000-8000-000000000997'
  let groupedVersion = 1
  let omitStockPage = false
  let exactStockQuantity: number | undefined
  let mismatchedStockItem = false
  let purchase: LocalInventory['AssetPurchase'] | null = null
  let warrantySnapshot: LocalInventory['PurchaseWarrantyPolicy'] | null = null
  let assetState: LocalInventory['PlacementAssetState'] = { placementId: placement.id, version: 1, quantity: 1, asset: null }
  let currentBox = { ...box }
  let packing: LocalInventory['PackingSession'] = { activeBoxId: null, area: null, boxes: [], sessionId: null }
  const closedBoxes = new Set<string>()
  function boxState(containerId: string): LocalInventory['PackingState'] {
    const isPacking = packing.boxes.some(row => row.box.id === containerId)
    const closed = closedBoxes.has(containerId)
    return { containerId, state: closed ? 'closed' : isPacking ? 'packing' : 'empty',
      packingBy: isPacking ? [{ accountId: session.accountId, displayName: 'owner' }] : [],
      closed: closed ? { at: '2026-12-23T00:00:00Z', byName: 'owner' } : null,
      itemKinds: 0, countedUnits: 0 }
  }
  function sessionBox(record: LocalInventory['Container']): LocalInventory['PackingSessionBox'] {
    const { containerId: _, ...state } = boxState(record.id)
    return { box: record, openedAt: null, ...state }
  }
  let policy: LocalInventory['WarrantyPolicy'] | null = null
  let losePolicyCreate = false
  let stalePolicyEdit = false
  let policyKey = ''
  const policyId = '018f0000-0000-7000-8000-000000000995'
  let preferences: LocalInventory['WorkspacePreferences'] = { showUpcoming: true, disabledWorkspaces: [] }
  let preferenceSaveGate: Promise<void> | null = null
  let labelLookupGate: Promise<void> | null = null
  let packingChangeGate: Promise<void> | null = null
  let packingAddGate: Promise<void> | null = null
  let boxDetailGate: Promise<void> | null = null
  let locationLookupResponse: Promise<Response> | null = null
  const recents: LocalInventory['RecentViews'] = { boxes: [], locations: [], items: [] }
  let dashboardPreviews: LocalInventory['FindArtworkPreview'][] = []
  let showContents = false
  let looseStock: LocalInventory['Placement'] | null = null
  const packedStock: LocalInventory['Placement'][] = []
  const stockReceipts = new Map<string, unknown>()
  const packingHistory = new Map<string, LocalInventory['PackingAddition'][]>()
  const packingDestinations = new Map<string, string>()
  let nextPackingSession = 99
  let loseUndo = false
  let nextPacked = 2000
  const recordPacking = (sessionId: string | undefined, itemId: string, quantity: number, kind: 'acquire' | 'transfer', destinationId: string) => {
    if (!sessionId) return
    const rows = packingHistory.get(sessionId) ?? []
    const id = '018f0000-0000-7000-8000-' + String(3000 + rows.length).padStart(12, '0')
    packingDestinations.set(id, destinationId)
    rows.unshift({ id, kind, itemId,
      containerId: box.id, itemCategory: items.find(row => row.id === itemId)?.category ?? null, itemName: items.find(row => row.id === itemId)?.name ?? 'Unknown item', quantity, occurredAt: '2026-12-08T06:50:00Z', undoneAt: null })
    packingHistory.set(sessionId, rows)
  }
  let losePack = false
  let sighting: LocalInventory['LocationConfirmation'] | null = null
  let failConfirmation = false
  let failItemActivity = false
  const media = new Map<string, LocalInventory['MediaEntry'] & { image: string | null }>()
  for (const [index, row] of roomGallery.entries()) {
    const id = '018f0000-0000-7000-8000-' + String(index + 1).padStart(12, '0')
    media.set(id, { id, category: 'location', title: row.name, visibility: 'system', systemKey: row.id, thumbnail: null, image: null })
  }
  const mediaLinks = new Map<string, string[]>()
  let nextMedia = 1000
  const customImages = new Map<string, string | null>()
  const gallerySelections = new Map<string, LocalInventory['RoomGalleryImageId'] | null>()
  let rooms: LocalInventory['Location'][] = [{ ...room }]
  let items: LocalInventory['CatalogueItem'][] = [{ ...item }]
  let secondaryBarcode = ''
  let productLookup: LocalInventory['BarcodeLookup'] | null = null
  const barcodesFor = (record: LocalInventory['CatalogueItem']) => [
    ...(record.upc && /^[0-9]{1,64}$/.test(record.upc) ? [record.upc] : []),
    ...(record.id === item.id && secondaryBarcode ? [secondaryBarcode] : []),
  ]
  let loseReferenceCreate = false
  let loseCatalogueCreate = false
  const catalogueReceipts = new Map<string, LocalInventory['CatalogueItem']>()
  let staleReferenceEdit = false
  let staleItemText = false
  const itemText = new Map<string, { description: string | null; notes: string | null }>()
  let loseCreate = false
  let staleEdit = false
  let expireWrite = false
  let created: LocalInventory['Container'] | null = null
  let signedIn = false
  let logoutFails = false
  let sessionFails = false
  let expireSearch = false
  let delayed: Promise<Response> | null = null
  const fetcher = vi.fn<typeof fetch>(async input => {
    const request = input as Request
    const url = new URL(request.url)
    const path = url.pathname
    if (path === '/api/local-auth/v1/session') {
      if (sessionFails) return json({ code: 'SERVICE_UNAVAILABLE', message: 'Unavailable' }, 503)
      return signedIn ? json(session) : json({ code: 'UNAUTHORIZED', message: 'Sign in' }, 401)
    }
    if (path === '/api/local-auth/v1/login') {
      signedIn = true
      return json(session)
    }
    if (path === '/api/local-auth/v1/logout') {
      if (logoutFails) return json({ code: 'SERVICE_UNAVAILABLE', message: 'Unavailable' }, 503)
      signedIn = false
      return new Response(null, { status: 204 })
    }
    if (!signedIn) return json({ code: 'UNAUTHORIZED', message: 'Sign in' }, 401)
    if (path === base + '/settings') return json({ data: { settings: settingsFixture() }, meta: { requestId: 'fixture' } })
    if (path === base + '/household-settings') return json({ data: { version: 1, defaultCurrency: 'CAD' }, meta: { requestId: 'fixture' } })
    if (path === base + '/packing-session' || path.startsWith(base + '/packing-session/')) {
      if (request.method === 'POST') {
        if (packingChangeGate) await packingChangeGate
        const body = await request.clone().json() as { expectedSessionId: string | null; containerId?: string; locationId?: string | null; closeBoxes?: boolean }
        if (request.headers.has('Idempotency-Key') || request.headers.has('If-Match')) return json({ code: 'VALIDATION' }, 400)
        if (body.expectedSessionId !== packing.sessionId) return json({ code: 'CONFLICT' }, 409)
        if (path.endsWith('/boxes') && body.containerId) {
          const record = created?.id === body.containerId ? created : currentBox
          if (!packing.sessionId) packing.sessionId = '018f0000-0000-7000-8000-' + String(nextPackingSession++).padStart(12, '0')
          if (!packing.boxes.some(row => row.box.id === record.id)) packing.boxes.push(sessionBox(record))
          packing.activeBoxId = record.id
        } else if (path.endsWith('/active')) {
          packing.activeBoxId = body.containerId ?? null
        } else if (path.endsWith('/area')) {
          packing.area = rooms.find(row => row.id === body.locationId) ?? null
        } else if (path.endsWith('/close')) {
          const id = path.split('/').at(-2)!
          closedBoxes.add(id)
          packing.boxes = packing.boxes.filter(row => row.box.id !== id)
          if (packing.activeBoxId === id) packing.activeBoxId = packing.boxes[0]?.box.id ?? null
          if (!packing.boxes.length) packing = { sessionId: null, area: null, activeBoxId: null, boxes: [] }
        } else if (path.endsWith('/reopen')) {
          closedBoxes.delete(path.split('/').at(-2)!)
        } else if (path.endsWith('/finish')) {
          if (body.closeBoxes) packing.boxes.forEach(row => closedBoxes.add(row.box.id))
          packing = { sessionId: null, area: null, activeBoxId: null, boxes: [] }
        }
      }
      return json({ data: { ...packing, boxes: packing.boxes.map(row => sessionBox(row.box)) }, meta: { requestId: 'fixture' } })
    }
    if (path.endsWith('/packing-state')) return json({ data: boxState(path.split('/').at(-2)!), meta: { requestId: 'fixture' } })
    if (path.endsWith('/packing-states')) return json({ data: url.searchParams.getAll('containerId').map(boxState), meta: { requestId: 'fixture' } })
    if (path.startsWith(base + '/packing-continuation/') && path.endsWith('/additions')) {
      const token = path.split('/').at(-2)!
      if (token !== packing.sessionId) return json({ code: 'NOT_FOUND' }, 404)
      const rows = packingHistory.get(token) ?? []
      const result = page(rows, url)
      return json({ ...result, data: rows.slice((result.meta.page - 1) * result.meta.pageSize, result.meta.page * result.meta.pageSize) })
    }
    if (path.startsWith(base + '/packing-additions/') && path.endsWith('/undo')) {
      const key = request.headers.get('Idempotency-Key')!
      if (stockReceipts.has(key)) return json(stockReceipts.get(key))
      const body = await request.clone().json() as LocalInventory['PackingUndoInput']
      const id = path.split('/').at(-2)!
      const row = packingHistory.get(body.packingSessionId)?.find(value => value.id === id)
      const index = packedStock.findIndex(value => value.id === packingDestinations.get(id))
      if (body.packingSessionId !== packing.sessionId || !row || row.undoneAt || index < 0) return json({ code: 'CONFLICT' }, 409)
      if (row.kind === 'transfer') {
        if (!looseStock) return json({ code: 'CONFLICT' }, 409)
        looseStock = { ...looseStock, quantity: looseStock.quantity + row.quantity, version: looseStock.version + 1 }
      }
      packedStock.splice(index, 1)
      row.undoneAt = '2026-12-08T07:00:00Z'
      const receipt = { data: { additionId: id, undoneAt: row.undoneAt }, meta: { requestId: 'fixture' } }
      stockReceipts.set(key, receipt)
      if (loseUndo) { loseUndo = false; throw new TypeError('lost undo response') }
      return json(receipt)
    }
    if (path === base + '/warranty-policies') {
      if (request.method === 'POST') {
        const key = request.headers.get('Idempotency-Key') ?? ''
        if (policy && key !== policyKey) return json({ code: 'CONFLICT' }, 409)
        if (!policy) {
          const body = await request.clone().json() as LocalInventory['SetWarrantyPolicy']
          policy = { ...body, id: policyId, groupId: session.groupId, version: 1 }
          policyKey = key
        }
        if (losePolicyCreate) { losePolicyCreate = false; throw new TypeError('lost policy creation response') }
        return json({ data: policy, meta: { requestId: 'fixture' } }, 201)
      }
      const q = url.searchParams.get('q')?.toLowerCase()
      return json(page(policy && (!q || policy.name.toLowerCase().includes(q)) ? [policy] : [], url))
    }
    if (path === base + '/warranty-policies/' + policyId && policy) {
      if (request.method === 'PATCH') {
        if (stalePolicyEdit) { stalePolicyEdit = false; policy = { ...policy, name: 'Changed elsewhere', version: policy.version + 1 } }
        if (request.headers.get('If-Match') !== '"' + policy.version + '"') return json({ code: 'VERSION_MISMATCH' }, 412)
        const body = await request.clone().json() as LocalInventory['SetWarrantyPolicy']
        policy = { ...policy, ...body, version: policy.version + 1 }
      }
      return json({ data: policy, meta: { requestId: 'fixture' } })
    }
    if (path === base + '/workspace-preferences') {
      if (request.method === 'POST') {
        if (preferenceSaveGate) await preferenceSaveGate
        preferences = await request.clone().json() as LocalInventory['WorkspacePreferences']
      }
      return json({ data: preferences, meta: { requestId: 'fixture' } })
    }
    if (path === base + '/find-artwork') return json({ data: dashboardPreviews, meta: { requestId: 'fixture' } })
    if (path === base + '/recent-views') {
      if (request.method === 'POST') {
        const body = await request.clone().json() as LocalInventory['RecentViewInput']
        if (body.kind === 'container') {
          const row = created?.id === body.resourceId ? created : currentBox
          recents.boxes = [row, ...recents.boxes.filter(x => x.id !== row.id)].slice(0, 3)
        } else if (body.kind === 'location') {
          const row = rooms.find(x => x.id === body.resourceId)
          if (row) recents.locations = [row, ...recents.locations.filter(x => x.id !== row.id)].slice(0, 3)
        } else {
          const row = items.find(x => x.id === body.resourceId)
          if (row) recents.items = [row, ...recents.items.filter(x => x.id !== row.id)].slice(0, 3)
        }
      }
      return json({ data: recents, meta: { requestId: 'fixture' } })
    }
    if (path === base + '/labels/resolve') {
      if (labelLookupGate) await labelLookupGate
      const code = url.searchParams.get('code')
      const foundRoom = rooms.find(value => code === labelCode('location', value))
      const data = code === labelCode('container', currentBox)
        ? { kind: 'container', container: currentBox }
        : foundRoom ? { kind: 'location', location: foundRoom } : null
      return data ? json({ data, meta: { requestId: 'fixture' } }) : json({ code: 'NOT_FOUND' }, 404)
    }
    if (path === base + '/locations') {
      if (request.method === 'POST') {
        const body = await request.clone().json() as LocalInventory['CreateLocation']
        const id = '018f0000-0000-7000-8000-000000000010'
        let record = rooms.find(value => value.id === id)
        if (!record) {
          record = { ...room, ...body, id, version: 1 }
          rooms.push(record)
        }
        if (loseReferenceCreate) { loseReferenceCreate = false; throw new TypeError('lost response') }
        return json({ data: record, meta: { requestId: 'fixture' } }, 201)
      }
      if (locationLookupResponse) return locationLookupResponse
      const term = url.searchParams.get('q')?.toLowerCase()
      return json(page(rooms.filter(row => !term || row.name.toLowerCase().includes(term)), url))
    }
    if (path.startsWith(base + '/barcodes/') && path.endsWith('/lookup')) {
      const code = path.split('/').at(-2)!
      return json({ data: productLookup ?? {
        code: code.length === 12 ? '0' + code : code, source: 'none', cached: false,
        household: { types: [], typeCount: 0, stock: [], stockCount: 0 }, global: [],
        suggestion: null, attribution: null, attempts: [{ provider: 'openfoodfacts', outcome: 'disabled' }],
      }, meta: { requestId: 'fixture' } })
    }
    if (path === base + '/catalogue-items/by-barcode') {
      return json(page(items.filter(row => barcodesFor(row).includes(url.searchParams.get('q') ?? '')).map(row => ({ ...row, barcodes: barcodesFor(row) })), url))
    }
    if (path === base + '/stock') {
      const purpose = url.searchParams.get('purpose')
      const current = individualPlacement ? { ...placement, version: assetState.version, quantity: 1 } : placement
      const details: LocalInventory['StockDetailsState'] = { placementId: current.id, itemId: item.id, version: current.version,
        quantity: current.quantity, assetId: null, purpose: 'household', lot: { id: '018f0000-0000-7000-8000-000000000991', version: 1,
          batchCode: 'TEST-BATCH', producedOn: '2026-12-01', expiresOn: '2027-06-01' } }
      const match: LocalInventory['SearchMatch'] = { item, placement: current, container: currentBox, effectiveLocationId: room.id, purpose: details.purpose }
      const rows = purpose === 'sale' || purpose === 'unassigned' || url.searchParams.get('expiry') === 'unknown' ||
        (url.searchParams.has('expiresBy') && url.searchParams.get('expiresBy')! < '2027-06-01') ? [] : [{ match, details }]
      return json(page(rows, url))
    }
    if (path === base + '/stock/by-barcode') {
      const record = items.find(row => row.id === placement.itemId)
      const rows = record && barcodesFor(record).includes(url.searchParams.get('q') ?? '') ? [{ item: record, placement, container: currentBox, effectiveLocationId: room.id }] : []
      return json(page(rows, url))
    }
    if (path === base + '/catalogue-items') {
      if (request.method === 'POST') {
        const key = request.headers.get('Idempotency-Key')!
        const previous = catalogueReceipts.get(key)
        if (previous) return json({ data: previous, meta: { requestId: 'fixture' } }, 201)
        const body = await request.clone().json() as LocalInventory['CreateCatalogueItem']
        const record: LocalInventory['CatalogueItem'] = { ...item, ...body, id: '018f0000-0000-7000-8000-' + String(10 + items.length).padStart(12, '0'), version: 1 }
        items.push(record)
        catalogueReceipts.set(key, { ...record })
        if (loseCatalogueCreate) { loseCatalogueCreate = false; throw new TypeError('lost response') }
        return json({ data: record, meta: { requestId: 'fixture' } }, 201)
      }
      const term = url.searchParams.get('q')?.toLowerCase()
      const matched = term ? items.filter(row => [row.name, row.upc, row.category].some(value => value?.toLowerCase().includes(term))) : items
      const result = page(matched, url)
      return json({ ...result, data: matched.slice((result.meta.page - 1) * result.meta.pageSize, result.meta.page * result.meta.pageSize) })
    }
    const mediaEntry = (id: string) => {
      const asset = media.get(id)!
      return { id: asset.id, title: asset.title, category: asset.category, thumbnail: asset.thumbnail, visibility: asset.visibility, systemKey: asset.systemKey }
    }
    const newMedia = (category: LocalInventory['MediaEntry']['category'], title: string, image: string, visibility: 'household' | 'private' = 'household') => {
      const id = '018f0000-0000-7000-8000-' + String(nextMedia++).padStart(12, '0')
      media.set(id, { id, category, title, image, thumbnail: image, visibility, systemKey: null })
      return id
    }
    if (path === base + '/media') {
      const ranked = rankedRoomGallery(url.searchParams.get('q') ?? '')
      const entries = [...media.keys()].reverse().map(mediaEntry)
      const system = ranked.flatMap(row => entries.filter(entry => entry.systemKey === row.id))
      const all = [...system, ...entries.filter(entry => !entry.systemKey)]
      const result = page(all, url)
      return json({ ...result, data: all.slice((result.meta.page - 1) * result.meta.pageSize, result.meta.page * result.meta.pageSize) })
    }
    if (path.startsWith(base + '/media/')) {
      const id = path.split('/').at(-1)!
      const asset = media.get(id)
      return asset ? json({ data: { id, image: asset.image, systemKey: asset.systemKey }, meta: { requestId: 'fixture' } }) : json({ code: 'NOT_FOUND' }, 404)
    }
    if (path.startsWith(base + '/media-links/')) {
      const [kind, id] = path.slice((base + '/media-links/').length).split('/')
      const record = kind === 'item' ? items.find(x => x.id === id) : kind === 'location' ? rooms.find(x => x.id === id) : currentBox.id === id ? currentBox : created
      if (!record) return json({ code: 'NOT_FOUND' }, 404)
      const key = kind + ':' + id
      let links = mediaLinks.get(key) ?? []
      if (request.method === 'PATCH') {
        if (request.headers.get('If-Match') !== '"' + record.version + '"') return json({ code: 'VERSION_MISMATCH' }, 412)
        const body = await request.clone().json() as LocalInventory['MediaChange']
        let mediaId: string
        if (body.action === 'upload' || body.action === 'replace') {
          mediaId = newMedia(kind as LocalInventory['MediaEntry']['category'], body.title, body.image,
            body.action === 'upload' ? body.visibility ?? 'household' : media.get(body.mediaId)?.visibility === 'private' ? 'private' : 'household')
          links = body.action === 'replace' ? links.map(value => value === body.mediaId ? mediaId : value) : [...links, mediaId]
        } else {
          mediaId = body.mediaId
          if (!media.has(mediaId)) return json({ code: 'NOT_FOUND' }, 404)
          if (body.action === 'detach') links = links.filter(value => value !== mediaId)
          else if (body.action === 'select') {
            links = [mediaId, ...links.slice(1).filter(value => value !== mediaId)]
            customImages.set(id, media.get(mediaId)!.image)
            gallerySelections.set(id, (media.get(mediaId)!.systemKey ?? null) as LocalInventory['RoomGalleryImageId'] | null)
          } else if (!links.includes(mediaId)) links = [...links, mediaId]
          else return json({ data: { version: record.version, mediaId }, meta: { requestId: 'fixture' } })
        }
        mediaLinks.set(key, links)
        if (media.get(mediaId)?.visibility !== 'private') record.version++
        return json({ data: { version: record.version, mediaId }, meta: { requestId: 'fixture' } })
      }
      const result = page(links.map(mediaEntry), url)
      return json({ data: { version: record.version, photos: result.data.slice((result.meta.page - 1) * result.meta.pageSize, result.meta.page * result.meta.pageSize) }, meta: result.meta })
    }
    if (request.method === 'GET' && path === base + '/catalogue-items/' + item.id + '/activity') {
      if (failItemActivity) {
        failItemActivity = false
        return json({ code: 'SERVICE_UNAVAILABLE', message: 'Unavailable' }, 503)
      }
      const events: LocalInventory['ItemActivity'][] = [
        { kind: 'stock_addition_undone', occurredAt: '2026-12-08T12:00:00Z' },
        { kind: 'stock_moved', occurredAt: '2026-12-07T12:00:00Z' },
        ...Array.from({ length: 22 }, () => ({ kind: 'metadata_changed' as const, occurredAt: '2026-12-06T12:00:00Z' })),
        { kind: 'created', occurredAt: '2026-12-05T12:00:00Z' },
      ]
      const result = page(events, url)
      return json({ data: events.slice((result.meta.page - 1) * result.meta.pageSize, result.meta.page * result.meta.pageSize), meta: result.meta })
    }
    if (request.method === 'GET' && path.endsWith('/stock-details')) {
      const id = path.split('/').at(-2)
      if (id === isolatedId && isolatedUnit) return json({ data: { placementId: id, itemId: item.id, version: isolatedUnit.version,
        quantity: 1, assetId: isolatedUnit.asset?.id ?? null, lot: null, purpose: null }, meta: { requestId: 'fixture' } })
      if (id !== placement.id) return json({ code: 'NOT_FOUND' }, 404)
      return json({ data: { placementId: id, itemId: item.id, version: groupedIdentification ? groupedVersion : individualPlacement ? assetState.version : placement.version,
        quantity: exactStockQuantity ?? (groupedIdentification ? (isolatedUnit ? 2 : 3) : individualPlacement ? 1 : placement.quantity),
        assetId: assetState.asset?.id ?? null, lot: null, purpose: 'household' }, meta: { requestId: 'fixture' } })
    }
    if (path === base + '/placements/' + placement.id + '/warranty-policy' && individualPlacement) {
      if (request.method === 'PATCH') {
        if (!purchase) return json({ code: 'INVALID' }, 400)
        if (request.headers.get('If-Match') !== '"' + assetState.version + '"') return json({ code: 'VERSION_MISMATCH' }, 412)
        const body = await request.clone().json() as LocalInventory['SetPurchaseWarranty']
        if (body.policy) {
          if (!policy || body.policy.policyId !== policy.id || body.policy.policyVersion !== policy.version) return json({ code: 'VERSION_MISMATCH' }, 412)
          const { groupId: _group, ...terms } = policy
          warrantySnapshot = { ...terms, currentVersion: policy.version }
        } else warrantySnapshot = null
        assetState = { ...assetState, version: assetState.version + 1 }
      }
      return json({ data: { placementId: placement.id, version: assetState.version, assetId: assetState.asset?.id ?? null, purchase,
        policy: warrantySnapshot ? { ...warrantySnapshot, currentVersion: policy?.version ?? warrantySnapshot.version } : null,
        estimatedExtendedExpiry: warrantySnapshot && purchase?.estimatedManufacturerExpiry === '2026-02-28' ? '2027-02-28' : null }, meta: { requestId: 'fixture' } })
    }
    if (path === base + '/placements/' + placement.id + '/purchase' && individualPlacement) {
      if (request.method === 'PATCH') {
        if (request.headers.get('If-Match') !== '"' + assetState.version + '"') return json({ code: 'VERSION_MISMATCH' }, 412)
        const body = await request.clone().json() as LocalInventory['SetAssetPurchase']
        // This fixture supplies the server projection for the known test case.
        purchase = { id: purchase?.id ?? '018f0000-0000-7000-8000-000000000998', ...body,
          estimatedManufacturerExpiry: body.purchaseDate === '2024-02-29' && body.warrantyDuration === 24 && body.warrantyUnit === 'months' ? '2026-02-28' : null }
        assetState = { ...assetState, version: assetState.version + 1,
          asset: assetState.asset ?? { id: '018f0000-0000-7000-8000-000000000999', serialNumber: null, modelNumber: null } }
      }
      return json({ data: { placementId: placement.id, version: assetState.version, assetId: assetState.asset?.id ?? null, purchase }, meta: { requestId: 'fixture' } })
    }
    if (groupedIdentification && path === base + '/placements/' + placement.id + '/asset') {
      const quantity = isolatedUnit ? 2 : 3
      if (request.method === 'GET') return json({ data: { placementId: placement.id, quantity, version: groupedVersion, asset: null }, meta: { requestId: 'fixture' } })
      if (request.method === 'PATCH') {
        if (request.headers.get('If-Match') !== '"' + groupedVersion + '"') return json({ code: 'VERSION_MISMATCH' }, 412)
        const body = await request.clone().json() as LocalInventory['SetPlacementAsset']
        if (body.identifyOne !== true || isolatedUnit) return json({ code: 'INVALID' }, 400)
        groupedVersion++
        isolatedUnit = { placementId: isolatedId, quantity: 1, version: 1,
          asset: { id: '018f0000-0000-7000-8000-000000000996', serialNumber: body.serialNumber, modelNumber: body.modelNumber } }
        return json({ data: isolatedUnit, meta: { requestId: 'fixture' } })
      }
    }
    if (isolatedUnit && path === base + '/placements/' + isolatedId + '/asset' && request.method === 'GET')
      return json({ data: isolatedUnit, meta: { requestId: 'fixture' } })
    if (isolatedUnit && [base + '/placements/' + isolatedId + '/purchase', base + '/placements/' + isolatedId + '/warranty-policy'].includes(path) && request.method === 'GET')
      return json({ data: { placementId: isolatedId, version: isolatedUnit.version, assetId: isolatedUnit.asset?.id, purchase: null, policy: null, estimatedExtendedExpiry: null }, meta: { requestId: 'fixture' } })
    if (path === base + '/placements/' + placement.id + '/asset' && individualPlacement) {
      if (request.method === 'GET') return json({ data: assetState, meta: { requestId: 'fixture' } })
      if (request.method === 'PATCH') {
        if (request.headers.get('If-Match') !== '"' + assetState.version + '"') return json({ code: 'VERSION_MISMATCH' }, 412)
        const body = await request.clone().json() as LocalInventory['SetPlacementAsset']
        assetState = { ...assetState, version: assetState.version + 1,
          asset: { id: assetState.asset?.id ?? '018f0000-0000-7000-8000-000000000999', ...body } }
        return json({ data: assetState, meta: { requestId: 'fixture' } })
      }
    }
    if (request.method === 'GET' && /^\/[^/]+$/.test(path.slice((base + '/placements').length)) &&
        path.startsWith(base + '/placements/')) {
      const id = path.split('/').at(-1)
      if (id === isolatedId && isolatedUnit) return json({ data: { item: items.find(value => value.id === item.id)!,
        placement: { ...placement, id: isolatedId, quantity: 1, version: isolatedUnit.version }, container: currentBox, effectiveLocationId: room.id, purpose: null }, meta: { requestId: 'fixture' } })
      if (id !== placement.id) return json({ code: 'NOT_FOUND' }, 404)
      const record = items.find(value => value.id === item.id)!
      const row: LocalInventory['SearchMatch'] = { item: record,
        placement: individualPlacement ? { ...placement, quantity: 1, version: assetState.version } : placement,
        container: currentBox, effectiveLocationId: room.id, purpose: 'household' }
      if (groupedIdentification) row.placement = { ...row.placement, quantity: isolatedUnit ? 2 : 3, version: groupedVersion }
      if (exactStockQuantity !== undefined) row.placement = { ...row.placement, quantity: exactStockQuantity }
      if (mismatchedStockItem) row.placement = { ...row.placement, itemId: room.id }
      return json({ data: row, meta: { requestId: 'fixture' } })
    }
    if (request.method === 'GET' && path.startsWith(base + '/catalogue-items/') && (path.endsWith('/details') || path.endsWith('/barcodes'))) {
      const record = items.find(value => value.id === path.split('/').at(-2))
      if (!record) return json({ code: 'NOT_FOUND' }, 404)
      return path.endsWith('/details') ? json(page([], url)) : json({ data: {
        itemId: record.id, version: record.version, barcodes: barcodesFor(record),
      }, meta: { requestId: 'fixture' } })
    }
    if (request.method === 'GET' && path.startsWith(base + '/catalogue-items/')) {
      const isPlacements = path.endsWith('/placements')
      const id = path.split('/').at(isPlacements ? -2 : -1)
      const record = items.find(value => value.id === id)
      if (!record) return json({ code: 'NOT_FOUND' }, 404)
      const rows: LocalInventory['SearchMatch'][] = id === item.id ? [{ item: record, placement: individualPlacement ? { ...placement, quantity: 1, version: assetState.version } : placement, container: currentBox, effectiveLocationId: room.id, purpose: 'household' }] : []
      if (groupedIdentification && rows[0]) {
        rows[0].placement = { ...rows[0].placement, quantity: isolatedUnit ? 2 : 3, version: groupedVersion }
        if (isolatedUnit) rows.push({ item: record, placement: { ...placement, id: isolatedId, quantity: 1, version: isolatedUnit.version }, container: currentBox, effectiveLocationId: room.id, purpose: null })
      }
      if (looseStock && looseStock.itemId === id) rows.push({ item: record, placement: looseStock, container: null, effectiveLocationId: room.id, purpose: null })
      for (const packed of packedStock.filter(row => row.itemId === id)) rows.push({ item: record, placement: packed, container: currentBox, effectiveLocationId: room.id, purpose: null })
      if (isPlacements) return json(page(omitStockPage ? rows.filter(row => row.placement.id !== placement.id) : rows, url, rows.length))
      return json({ data: { item: record, recordedQuantity: rows.reduce((total, row) => total + row.placement.quantity, 0),
        placementCount: rows.length, ...(itemText.get(record.id) ?? { description: null, notes: null }) }, meta: { requestId: 'fixture' } })
    }
    if (request.method === 'PATCH' && path.startsWith(base + '/catalogue-items/') && path.endsWith('/text')) {
      const id = path.split('/').at(-2)!
      const record = items.find(value => value.id === id)!
      const existing = itemText.get(id) ?? { description: null, notes: null }
      if (staleItemText) {
        staleItemText = false
        items = items.map(value => value.id === id ? { ...value, version: value.version + 1 } : value)
        itemText.set(id, { ...existing, notes: 'Edited elsewhere' })
        return json({ code: 'VERSION_MISMATCH', message: 'Stale' }, 412)
      }
      if (request.headers.get('If-Match') !== '"' + record.version + '"') return json({ code: 'VERSION_MISMATCH' }, 412)
      const body = await request.clone().json() as LocalInventory['UpdateItemText']
      const next = { ...existing, ...body }
      itemText.set(id, next)
      items = items.map(value => value.id === id ? { ...value, version: value.version + 1 } : value)
      return json({ data: { ...next, version: record.version + 1 }, meta: { requestId: 'fixture' } })
    }
    if (request.method === 'PATCH' && path.startsWith(base + '/catalogue-items/')) {
      const id = path.split('/').at(-1)
      const original = items.find(value => value.id === id)!
      if (staleReferenceEdit) {
        staleReferenceEdit = false
        items = items.map(value => value.id === id ? { ...value, name: 'Edited elsewhere', version: 2 } : value)
        return json({ code: 'VERSION_MISMATCH', message: 'Stale' }, 412)
      }
      const body = await request.clone().json() as LocalInventory['UpdateCatalogueItem']
      const result = { ...original, ...body, version: original.version + 1 }
      items = items.map(value => value.id === id ? result : value)
      return json({ data: result, meta: { requestId: 'fixture' } })
    }
    if (path.startsWith(base + '/locations/') && path.endsWith('/custom-image')) {
      const id = path.split('/').at(-2)!
      const original = rooms.find(value => value.id === id)!
      if (request.method === 'PATCH') {
        if (request.headers.get('If-Match') !== '"' + original.version + '"') return json({ code: 'VERSION_MISMATCH' }, 412)
        const body = await request.clone().json() as LocalInventory['CustomLocationImage']
        customImages.set(id, body.image)
        mediaLinks.set('location:' + id, body.image === null ? [] : [newMedia('location', original.name, body.image)])
        gallerySelections.set(id, null)
        original.version++
      }
      return json({ data: { image: customImages.get(id) ?? null, version: original.version }, meta: { requestId: 'fixture' } })
    }
    if (path.startsWith(base + '/locations/') && path.endsWith('/gallery')) {
      const id = path.split('/').at(-2)!
      const original = rooms.find(value => value.id === id)!
      if (!original) return json({ code: 'NOT_FOUND' }, 404)
      if (request.method === 'PATCH') {
        if (request.headers.get('If-Match') !== '"' + original.version + '"') return json({ code: 'VERSION_MISMATCH' }, 412)
        const body = await request.clone().json() as LocalInventory['LocationGallery']
        gallerySelections.set(id, body.imageId)
        customImages.set(id, null)
        mediaLinks.set('location:' + id, [])
        original.version++
      }
      return json({ data: { imageId: gallerySelections.get(id) ?? null, version: original.version }, meta: { requestId: 'fixture' } })
    }
    if (request.method === 'PATCH' && path.startsWith(base + '/locations/')) {
      const id = path.split('/').at(-1)
      const original = rooms.find(value => value.id === id)!
      const body = await request.clone().json() as LocalInventory['UpdateLocation']
      const result = { ...original, ...body, version: original.version + 1 }
      rooms = rooms.map(value => value.id === id ? result : value)
      return json({ data: result, meta: { requestId: 'fixture' } })
    }
    if (path === base + '/locations/' + room.id + '/containers') {
      return json(page([{ container: currentBox, confirmation: sighting }], url))
    }
    if (path === base + '/containers') {
      if (request.method === 'POST') {
        if (expireWrite) return json({ code: 'UNAUTHORIZED', message: 'Sign in' }, 401)
        const body = await request.clone().json() as LocalInventory['CreateContainer']
        created ??= { ...box, qrStatus: null, ...body, id: '018f0000-0000-7000-8000-000000000007', number: 43, version: 1 }
        if (loseCreate) { loseCreate = false; throw new TypeError('connection lost after commit') }
        return json({ data: created, meta: { requestId: 'fixture' } }, 201)
      }
      if (url.searchParams.has('q')) {
        if (delayed) return delayed
        return json(page([box], url))
      }
      return json(page(created ? [currentBox, created] : [currentBox], url, 25))
    }
    if (path === base + '/search') {
      if (expireSearch) { signedIn = false; return json({ code: 'UNAUTHORIZED', message: 'Sign in' }, 401) }
      const result: LocalInventory['SearchMatch'] = { item: items[0], placement, container: currentBox, effectiveLocationId: room.id }
      // Loose stock exists only in packing tests that add it explicitly.
      const loose: LocalInventory['SearchMatch'][] = looseStock ? [{ item: items[0], placement: looseStock, container: null, effectiveLocationId: room.id }] : []
      return json(page(url.searchParams.get('q') === 'yellow' ? [] : [result, ...loose], url))
    }
    if (path === base + '/containers/' + box.id + '/stock') {
      // Packing screen contents: the same records as the box placements read.
      const rows = [...(showContents ? [placement] : []), ...packedStock].map(row => ({
        item: items.find(value => value.id === row.itemId) ?? items[0], placement: row, container: currentBox, effectiveLocationId: room.id }))
      return json(page(rows, url))
    }
    if (path === base + '/containers/' + box.id + '/activity') {
      return json(page([{ kind: 'physical_confirm', occurredAt: '2026-12-07T12:00:00Z' }, { kind: 'move', occurredAt: '2026-12-06T12:00:00Z' }], url))
    }
    if (path === base + '/containers/' + box.id + '/confirmation') {
      if (failConfirmation) return json({ code: 'SERVICE_UNAVAILABLE', message: 'Unavailable' }, 503)
      if (request.method === 'POST') {
        const body = await request.clone().json() as LocalInventory['ConfirmContainerLocation']
        currentBox = { ...currentBox, version: currentBox.version + 1 }
        sighting = { locationId: body.locationId, version: currentBox.version, recordedAt: '2026-12-07T12:00:00Z' }
        return json({ data: { container: currentBox, confirmation: sighting }, meta: { requestId: 'fixture' } })
      }
      return json({ data: { confirmation: sighting }, meta: { requestId: 'fixture' } })
    }
    if (created && path === base + '/containers/' + created.id + '/confirmation') {
      return json({ data: { confirmation: null }, meta: { requestId: 'fixture' } })
    }
    if (path === base + '/containers/' + box.id) {
      if (request.method === 'GET' && boxDetailGate) await boxDetailGate
      if (request.method === 'PATCH') {
        if (staleEdit) {
          staleEdit = false
          currentBox = { ...currentBox, version: 2, label: 'Updated elsewhere' }
          return json({ code: 'VERSION_MISMATCH', message: 'Stale' }, 412)
        }
        const body = await request.clone().json() as LocalInventory['UpdateContainerDetails']
        currentBox = { ...currentBox, ...body, version: currentBox.version + 1 }
      }
      return json({ data: currentBox, meta: { requestId: 'fixture' } })
    }
    if (created && path === base + '/containers/' + created.id) return json({ data: created, meta: { requestId: 'fixture' } })
    if (created && path === base + '/containers/' + created.id + '/stock') return json(page([], url))
    if (created && path === base + '/containers/' + created.id + '/placements') return json(page([], url))
    if (path === base + '/containers/' + box.id + '/placements') {
      if (request.method === 'POST') {
        if (packingAddGate) await packingAddGate
        const key = request.headers.get('Idempotency-Key')!
        if (stockReceipts.has(key)) return json(stockReceipts.get(key), 201)
        const body = await request.clone().json() as LocalInventory['CreatePackedPlacement']
        if (body.packingSessionId && body.packingSessionId !== packing.sessionId) return json({ code: 'CONFLICT' }, 409)
        const record: LocalInventory['Placement'] = { ...placement, itemId: body.itemId, quantity: body.quantity, notes: body.notes ?? null, id: '018f0000-0000-7000-8000-' + String(nextPacked++).padStart(12, '0') }
        packedStock.push(record)
        recordPacking(body.packingSessionId, record.itemId, record.quantity, 'acquire', record.id)
        const receipt = { data: record, meta: { requestId: 'fixture' } }
        stockReceipts.set(key, receipt)
        if (losePack) { losePack = false; throw new TypeError('lost response') }
        return json(receipt, 201)
      }
      return json(page([...(showContents ? [individualPlacement ? { ...placement, quantity: 1, version: assetState.version } : placement] : []), ...packedStock], url))
    }
    if (looseStock && path === base + '/placements/' + looseStock.id + '/transfer') {
      const key = request.headers.get('Idempotency-Key')!
      if (stockReceipts.has(key)) return json(stockReceipts.get(key))
      if (request.headers.get('If-Match') !== '"' + looseStock.version + '"') return json({ code: 'VERSION_MISMATCH' }, 412)
      const body = await request.clone().json() as LocalInventory['TransferPlacement']
      if (!('containerId' in body) || body.containerId !== box.id || body.quantity > looseStock.quantity) return json({ code: 'CONFLICT' }, 409)
      const destination = { ...looseStock, id: '018f0000-0000-7000-8000-000000002999', containerId: box.id, locationId: null, quantity: body.quantity, version: 1 }
      looseStock = { ...looseStock, quantity: looseStock.quantity - body.quantity, version: looseStock.version + 1 }
      packedStock.push(destination)
      recordPacking('packingSessionId' in body ? body.packingSessionId : undefined, destination.itemId, destination.quantity, 'transfer', destination.id)
      const receipt = { data: { remaining: looseStock, destination }, meta: { requestId: 'fixture' } }
      stockReceipts.set(key, receipt)
      return json(receipt)
    }
    throw new Error('Unexpected request ' + path)
  })
  return {
    fetcher, api: createLocalApi(fetcher), signIn: () => { signedIn = true },
    delayPreferenceSave: (gate: Promise<void>) => { preferenceSaveGate = gate },
    delayLabelLookup: (gate: Promise<void>) => { labelLookupGate = gate },
    delayPackingChange: (gate: Promise<void>) => { packingChangeGate = gate },
    delayPackingAdd: (gate: Promise<void>) => { packingAddGate = gate },
    delayBoxDetail: (gate: Promise<void>) => { boxDetailGate = gate },
    delayLocations: (response: Promise<Response>) => { locationLookupResponse = response },
    packingMany: () => { packing = { boxes: [...[43, 44].map(number => sessionBox({ ...box, number, id: '018f0000-0000-7000-8000-0000000000' + number })), sessionBox(box)], activeBoxId: box.id, area: null, sessionId: '018f0000-0000-7000-8000-000000000099' } },
    packingElsewhere: () => { packing = { boxes: [sessionBox({ ...box, id: '018f0000-0000-7000-8000-000000000987', number: 43 })], activeBoxId: '018f0000-0000-7000-8000-000000000987', area: null, sessionId: '018f0000-0000-7000-8000-000000000098' } },
    dashboardArtwork: (rows: LocalInventory['FindArtworkPreview'][]) => {
      dashboardPreviews = rows
      recents.items = [item]
      recents.locations = [room]
      recents.boxes = [box]
      packing = { boxes: [sessionBox(box)], activeBoxId: box.id, area: null, sessionId: 'fixture-session' }
    },
    showContents: () => { showContents = true },
    productLookup: (answer: LocalInventory['BarcodeLookup']) => { productLookup = answer },
    secondaryBarcode: () => { items = [{ ...item, upc: '000123' }]; secondaryBarcode = '000456' },
    barcodeItems: () => { items = [{ ...item, upc: '000123' }, { ...item, id: '018f0000-0000-7000-8000-000000000994', name: 'Second matching product', upc: '000123' }, { ...item, id: '018f0000-0000-7000-8000-000000000993', name: 'Substring only', upc: '1000123' }] },
    addLooseStock: () => { looseStock = { ...placement, id: '018f0000-0000-7000-8000-000000002001', containerId: null, locationId: room.id, quantity: 5, version: 3 } },
    losePack: () => { losePack = true },
    loseUndo: () => { loseUndo = true },
    failConfirmation: () => { failConfirmation = true },
    failItemActivity: () => { failItemActivity = true },
    individualPlacement: () => { individualPlacement = true },
    groupedIdentification: () => { groupedIdentification = true },
    omitStockPage: (value: boolean) => { omitStockPage = value },
    exactStockQuantity: (value: number) => { exactStockQuantity = value },
    mismatchedStockItem: () => { mismatchedStockItem = true },
    staleItemText: () => { staleItemText = true },
    loseCatalogueCreate: () => { loseCatalogueCreate = true },
    losePolicyCreate: () => { losePolicyCreate = true },
    stalePolicyEdit: () => { stalePolicyEdit = true },
    existingWarrantySnapshot: () => {
      purchase = { id: '018f0000-0000-7000-8000-000000000998', purchaseDate: '2024-02-29',
        amount: '12345678.9012', currency: 'CAD', store: null, warrantyDuration: 24, warrantyUnit: 'months',
        estimatedManufacturerExpiry: '2026-02-28' }
      assetState = { ...assetState, version: 2, asset: { id: '018f0000-0000-7000-8000-000000000999', serialNumber: null, modelNumber: null } }
      warrantySnapshot = { id: '018f0000-0000-7000-8000-000000000995', name: 'Example card', version: 1, currentVersion: 2,
        mode: 'double', fixedDuration: null, fixedUnit: null, capDuration: 1, capUnit: 'years', capBasis: 'additional' }
      const { currentVersion: _current, ...terms } = warrantySnapshot
      policy = { ...terms, groupId: session.groupId, name: 'Revised card', version: 2 }
    },
    loseReferenceCreate: () => { loseReferenceCreate = true }, staleReferenceEdit: () => { staleReferenceEdit = true },
    loseCreate: () => { loseCreate = true }, staleEdit: () => { staleEdit = true }, expireWrite: () => { expireWrite = true },
    failLogout: () => { logoutFails = true }, failSession: () => { sessionFails = true },
    expireSearch: () => { expireSearch = true }, delayBoxes: (promise: Promise<Response>) => { delayed = promise },
  }
}

// Every test starts at a clean URL unless it explicitly models a deep link.
beforeEach(() => { window.history.replaceState(null, '', window.location.pathname + window.location.search) })
afterEach(() => { window.history.replaceState(null, '', window.location.pathname + window.location.search) })

describe('modern authenticated Vue entry', () => {
  it.each(['#/settings', settingsRoot, settingsRoot + '/account'])('redirects %s to Household, shows working tabs in order and routes to their groups', async hash => {
    const f = fixture()
    f.signIn()
    window.history.replaceState(null, '', hash)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      expect(window.location.hash).toBe(settingsRoot + '/household')
      const tabs = wrapper.get('nav[aria-label="Settings tabs"]')
      expect(tabs.findAll('button').map(button => button.text())).toEqual(['Household', 'Workspaces', 'Scanner'])
      expect(tabs.get('[aria-current="page"]').text()).toBe('Household')
      expect(wrapper.get('[aria-label="Default currency"]').text()).toContain('Instance default: CAD')
      expect(wrapper.get('[aria-label="Purchases & warranties"]').text()).toContain('Warranty policies')
      expect(wrapper.get<HTMLSelectElement>('#setting-household\\.currency').element.value).toBe('CAD')
      expect(wrapper.find('[data-tab=account]').exists()).toBe(false)
      await tabs.get('[data-tab=workspaces]').trigger('click')
      await flushPromises()
      expect(wrapper.get('[aria-label="Visible workspaces"]').text()).toContain('Your account')
      expect(wrapper.find('[aria-label="Purchases & warranties"]').exists()).toBe(false)
      expect(wrapper.find('.scanner-settings').exists()).toBe(false)
      await tabs.get('[data-tab=scanner]').trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe(settingsRoot + '/scanner')
      expect(wrapper.get('.scanner-settings').text()).toContain('On this device')
      expect(wrapper.find('[aria-label="Visible workspaces"]').exists()).toBe(false)
      const beep = wrapper.get('.scanner-settings input')
      const initial = (beep.element as HTMLInputElement).checked
      await beep.setValue(!initial)
      await tabs.get('[data-tab=household]').trigger('click')
      await tabs.get('[data-tab=scanner]').trigger('click')
      expect((wrapper.get('.scanner-settings input').element as HTMLInputElement).checked).toBe(!initial)
      await wrapper.get('.scanner-settings input').setValue(initial)
      await tabs.get('[data-tab=household]').trigger('click')
      await wrapper.get('[aria-label="Account options"]').trigger('click')
      await wrapper.get('.local-signout').trigger('click')
      await flushPromises()
      expect(wrapper.get('h1').text()).toBe('Welcome to Comb.')
    } finally { wrapper.unmount() }
  })

  it('uses the phone Settings list, Back, and shareable tab links', async () => {
    const width = Object.getOwnPropertyDescriptor(window, 'innerWidth')!
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 390 })
    const f = fixture()
    f.signIn()
    window.history.replaceState(null, '', '#/settings')
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    try {
      await flushPromises()
      expect(window.location.hash).toBe(settingsRoot + '/household')
      expect(wrapper.get('h1').text()).toBe('Household')
      expect(wrapper.find('nav[aria-label="Settings tabs"]').exists()).toBe(false)
      await wrapper.get('.settings-back').trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe(settingsRoot)
      expect(document.activeElement).toBe(wrapper.get('[data-tab=household]').element)
      expect(wrapper.get('h1').text()).toBe('Settings')
      expect(wrapper.find('.settings-groups').exists()).toBe(false)
      expect(wrapper.findAll('nav[aria-label="Settings tabs"] button').map(button => button.attributes('data-tab'))).toEqual(['household', 'workspaces', 'scanner'])
      Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1024 })
      window.dispatchEvent(new Event('resize'))
      await flushPromises()
      expect(window.location.hash).toBe(settingsRoot + '/household')
      expect(wrapper.get('nav[aria-label="Settings tabs"] [aria-current="page"]').text()).toBe('Household')
      Object.defineProperty(window, 'innerWidth', { configurable: true, value: 390 })
      window.dispatchEvent(new Event('resize'))
      await flushPromises()
      await wrapper.get('.settings-back').trigger('click')
      await flushPromises()
      await wrapper.get('[data-tab=household]').trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe(settingsRoot + '/household')
      expect(wrapper.get('h1').text()).toBe('Household')
      window.history.replaceState(null, '', settingsRoot + '/scanner')
      window.dispatchEvent(new PopStateEvent('popstate'))
      await flushPromises()
      expect(wrapper.get('h1').text()).toBe('Scanner')
      expect(wrapper.find('.scanner-settings').exists()).toBe(true)
      window.history.replaceState(null, '', '#/groups/018f0000-0000-7000-8000-000000000999/settings/household')
      window.dispatchEvent(new PopStateEvent('popstate'))
      await flushPromises()
      expect(wrapper.text()).toContain('This link belongs to a different household.')
      expect(wrapper.find('#setting-household\\.currency').exists()).toBe(false)
    } finally { wrapper.unmount(); Object.defineProperty(window, 'innerWidth', width) }
  })

  it('keeps the Settings route and draft locked while the real preferences save is pending', async () => {
    const f = fixture()
    f.signIn()
    let release!: () => void
    f.delayPreferenceSave(new Promise<void>(resolve => { release = resolve }))
    window.history.replaceState(null, '', settingsRoot + '/workspaces')
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      const settings = () => wrapper.get('[aria-label="Settings"]')
      await settings().get('input[role="switch"]').setValue(false)
      await settings().get('form').trigger('submit')
      await flushPromises()
      expect(settings().get('fieldset').attributes('disabled')).toBeDefined()
      expect(settings().text()).toContain('Saving…')
      const nav = (name: string) => wrapper.findAll('.nav-link').find(button => button.text() === name)!
      await nav('Labels').trigger('click')
      expect(window.location.hash).toBe(settingsRoot + '/workspaces')
      expect(wrapper.get('[data-tab=household]').attributes('disabled')).toBeDefined()
      await wrapper.get('[data-tab=household]').trigger('click')
      expect(window.location.hash).toBe(settingsRoot + '/workspaces')
      await wrapper.get('a[aria-label="Comb home"]').trigger('click')
      expect(window.location.hash).toBe(settingsRoot + '/workspaces')
      expect(wrapper.text()).toContain('Finish or cancel the current action before navigating.')
      window.history.replaceState(null, '', '#/labels')
      window.dispatchEvent(new PopStateEvent('popstate'))
      await flushPromises()
      expect(window.location.hash).toBe(settingsRoot + '/workspaces')
      expect(settings().get('fieldset').attributes('disabled')).toBeDefined()
      expect((settings().get('input[role="switch"]').element as HTMLInputElement).checked).toBe(false)
      release()
      await flushPromises()
      expect(settings().get('fieldset').attributes('disabled')).toBeUndefined()
      await wrapper.get('a[aria-label="Comb home"]').trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe('#/home')
      await nav('Settings').trigger('click')
      await flushPromises()
      await wrapper.get('[data-tab=workspaces]').trigger('click')
      await flushPromises()
      expect((settings().get('input[role="switch"]').element as HTMLInputElement).checked).toBe(false)
      const saves = f.fetcher.mock.calls.map(([request]) => request as Request).filter(request =>
        request.method === 'POST' && new URL(request.url).pathname === base + '/workspace-preferences')
      expect(saves).toHaveLength(1)
    } finally { release(); wrapper.unmount() }
  })

  it('does not display a late Labels lookup response after leaving and reopening the workspace', async () => {
    const f = fixture()
    f.signIn()
    let release!: () => void
    f.delayLabelLookup(new Promise<void>(resolve => { release = resolve }))
    window.history.replaceState(null, '', '#/labels')
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      await wrapper.get('.local-label-lookup > button').trigger('click')
      await wrapper.get('#local-qr-code').setValue(labelCode('container', box))
      await wrapper.get('.local-label-lookup form').trigger('submit')
      await flushPromises()
      expect(wrapper.text()).toContain('Looking up…')
      await wrapper.findAll('.nav-link').find(button => button.text() === 'Settings')!.trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe(settingsRoot + '/household')
      expect(wrapper.get('[aria-label="Default currency"]').text()).toContain('Instance default: CAD')
      expect(wrapper.get('[aria-label="Purchases & warranties"]').text()).toContain('Warranty policies')
      release()
      await flushPromises()
      await wrapper.findAll('.nav-link').find(button => button.text() === 'Labels')!.trigger('click')
      await wrapper.get('.local-label-lookup > button').trigger('click')
      expect(wrapper.find('.local-label-result').exists()).toBe(false)
      expect(wrapper.text()).not.toContain('Looking up…')
    } finally { release(); wrapper.unmount() }
  })

  it('opens Home by default and keeps exactly one active navigation item on every representative route', async () => {
    const f = fixture()
    f.signIn()
    const prefix = '#/groups/' + session.groupId
    const routes = [
      ['', 'Home'], ['#/', 'Home'], ['#/home', 'Home'], ['#/find', 'Find'],
      ['#/pack', 'Pack'], ['#/locations', 'Locations'], ['#/items', 'Items'],
      ['#/labels', 'Labels'], ['#/settings', 'Settings'],
      [prefix + '/boxes/' + box.id, 'Pack'], [prefix + '/items/' + item.id, 'Items'],
      [prefix + '/locations/' + room.id, 'Locations'],
      [prefix + '/boxes/' + box.id + '/move', 'Pack'],
      [prefix + '/locations/place-box-first', 'Locations'],
    ]
    for (const [hash, active] of routes) {
      window.history.replaceState(null, '', hash || window.location.pathname + window.location.search)
      const wrapper = mount(LocalApp, { props: { api: f.api } })
      try {
        await flushPromises()
        const nav = wrapper.get('nav[aria-label="Main navigation"]')
        expect(nav.findAll('[aria-current="page"]').map(button => button.text())).toEqual([active])
        expect(nav.findAll('.active').map(button => button.text())).toEqual([active])
        expect(wrapper.findAll('main > header.comb-top-bar')).toHaveLength(1)
        expect(wrapper.get('.comb-top-section').text()).toBe(active)
        expect(wrapper.findAll('#modern-search')).toHaveLength(1)
        expect(wrapper.findAll('h1')).toHaveLength(1)
        if (['#/find', '#/pack'].includes(hash)) expect(wrapper.get('h1').text()).toBe(active)
        expect(wrapper.get('a[aria-label="Comb home"]').attributes('href')).toBe('#/home')
        if (!hash || hash === '#/' || hash === '#/home') {
          expect(window.location.hash).toBe('#/home')
          expect(wrapper.get('h1').text()).toBe('Home')
        }
      } finally { wrapper.unmount() }
    }
  })

  it('shows the shared packing pill across routes, counts boxes and does not resume an open screen', async () => {
    const f = fixture()
    f.signIn()
    f.packingMany()
    window.history.replaceState(null, '', '#/locations')
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      const pill = () => wrapper.get('.comb-top-bar button[aria-label="Packing, 3 boxes open"]')
      expect(pill().findAll('.comb-packing-number').map(badge => badge.text())).toEqual(['42', '43', '+1'])
      expect(pill().text()).toContain('Packing · 3 boxes')
      expect(pill().attributes('aria-current')).toBeUndefined()
      await pill().trigger('click')
      await flushPromises()
      expect(wrapper.find('[aria-label="Quick packing"]').exists()).toBe(true)
      expect(pill().attributes('aria-current')).toBe('page')
      const before = f.fetcher.mock.calls.length
      const route = window.location.hash
      await pill().trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe(route)
      expect(f.fetcher.mock.calls).toHaveLength(before)
    } finally { wrapper.unmount() }
  })

  it('resumes packing from the Home greeting without adding a session write', async () => {
    const f = fixture()
    f.signIn()
    f.packingMany()
    window.history.replaceState(null, '', '#/home')
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      const chip = wrapper.get('.comb-greeting-chips').findAll('button').find(button => button.text() === '3 boxes packing')!
      const before = f.fetcher.mock.calls.filter(([request]) => (request as Request).method === 'POST' && (request as Request).url.includes('/packing-session')).length
      await chip.trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe('#/groups/' + session.groupId + '/boxes/' + box.id + '/pack')
      expect(wrapper.find('[aria-label="Quick packing"]').exists()).toBe(true)
      expect(f.fetcher.mock.calls.filter(([request]) => (request as Request).method === 'POST' && (request as Request).url.includes('/packing-session'))).toHaveLength(before)
    } finally { wrapper.unmount() }
  })

  it('uses global Find search while actively packing and keeps Pack list box search', async () => {
    const f = fixture()
    f.signIn()
    f.packingMany()
    window.history.replaceState(null, '', '#/pack')
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      expect(wrapper.get('#modern-search').attributes('placeholder')).toBe('Search boxes')
      await wrapper.get('.comb-packing-pill').trigger('click')
      await flushPromises()
      expect(wrapper.find('[aria-label="Quick packing"]').exists()).toBe(true)
      expect(wrapper.get('#modern-search').attributes('placeholder')).toBe('Search everything')
      await wrapper.get('#modern-search').setValue('Lantern')
      await wrapper.get('form[role="search"]').trigger('submit')
      await flushPromises()
      expect(window.location.hash).toBe('#/find')
      expect(wrapper.find('[aria-label="Quick packing"]').exists()).toBe(false)
      expect(wrapper.get('.results-list').text()).toContain('Lantern')
      expect(wrapper.get('.comb-packing-pill').attributes('aria-current')).toBeUndefined()
      expect(f.fetcher.mock.calls.map(([request]) => request as Request).filter(request => request.method === 'POST' && new URL(request.url).pathname.includes('/packing-session'))).toHaveLength(0)
    } finally { wrapper.unmount() }
  })

  it('uses the visible Labels page heading as its only h1', async () => {
    const f = fixture()
    f.signIn()
    window.history.replaceState(null, '', '#/labels')
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      expect(wrapper.findAll('h1')).toHaveLength(1)
      expect(wrapper.get('h1').text()).toBe('Labels')
      expect(wrapper.get('h1').classes()).not.toContain('comb-visually-hidden')
      expect(wrapper.get('h1').isVisible()).toBe(true)
    } finally { wrapper.unmount() }
  })

  it('hides the packing pill without an open session and submits shared Locations search to Find once', async () => {
    const f = fixture()
    f.signIn()
    window.history.replaceState(null, '', '#/locations')
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      expect(wrapper.find('.comb-packing-pill').exists()).toBe(false)
      expect(wrapper.get('#modern-search').attributes('placeholder')).toBe('Search everything')
      await wrapper.get('#modern-search').setValue('Lantern')
      await wrapper.get('.comb-top-bar form[role="search"]').trigger('submit')
      await flushPromises()
      expect(window.location.hash).toBe('#/find')
      expect(wrapper.get('.results-list').text()).toContain('Lantern')
      const searches = f.fetcher.mock.calls.map(([request]) => new URL((request as Request).url)).filter(url => url.pathname === base + '/search')
      expect(searches.map(url => url.searchParams.get('q'))).toEqual(['Lantern'])
      await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
      await flushPromises()
      expect(wrapper.get('#modern-search').attributes('placeholder')).toBe('Search boxes')
    } finally { wrapper.unmount() }
  })

  it('expands phone search, focuses the input and restores focus on Escape and Close', async () => {
    const width = Object.getOwnPropertyDescriptor(window, 'innerWidth')!
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 390 })
    const f = fixture()
    f.signIn()
    f.packingMany()
    window.history.replaceState(null, '', '#/locations')
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    const open = () => wrapper.get('button[aria-label="Open search"]')
    const input = () => wrapper.get('#modern-search')
    try {
      await flushPromises()
      expect(wrapper.get('.comb-top-bar a[aria-label="Comb home"]').attributes('href')).toBe('#/home')
      const pill = wrapper.get('.comb-top-bar button[aria-label="Packing, 3 boxes open"]')
      expect(pill.text()).toBe('3')
      expect(pill.findAll('.comb-packing-number')).toHaveLength(0)
      expect(input().isVisible()).toBe(false)
      await open().trigger('click')
      await flushPromises()
      expect(input().isVisible()).toBe(true)
      expect(document.activeElement).toBe(input().element)
      await input().trigger('keydown', { key: 'Escape' })
      await flushPromises()
      expect(input().isVisible()).toBe(false)
      expect(document.activeElement).toBe(open().element)
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', metaKey: true }))
      await flushPromises()
      expect(document.activeElement).toBe(input().element)
      await wrapper.get('button[aria-label="Close search"]').trigger('click')
      await flushPromises()
      expect(input().isVisible()).toBe(false)
      expect(document.activeElement).toBe(open().element)
    } finally { wrapper.unmount(); Object.defineProperty(window, 'innerWidth', width) }
  })

  it('renders exactly five phone nav actions, exposes More destinations and guards them with the route lock', async () => {
    const width = Object.getOwnPropertyDescriptor(window, 'innerWidth')!
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 390 })
    const f = fixture()
    f.signIn()
    window.history.replaceState(null, '', '#/locations')
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    const blocker = document.createElement('dialog')
    try {
      await flushPromises()
      const nav = () => wrapper.get('nav[aria-label="Main navigation"]')
      expect(nav().findAll('button').map(row => row.text())).toEqual(['Home', 'Find', 'Scan', 'Pack', 'More'])
      expect(nav().findAll('button')[2]!.classes()).toContain('comb-nav-scan')
      expect(nav().findAll('[aria-current="page"]').map(row => row.text())).toEqual(['More'])
      await nav().findAll('button')[4]!.trigger('click')
      await flushPromises()
      const more = () => wrapper.get('nav[aria-label="More destinations"]')
      expect(more().findAll('button').map(row => row.text())).toEqual(['Locations', 'Items', 'Labels', 'Settings'])
      expect(more().findAll('[aria-current="page"]').map(row => row.text())).toEqual(['Locations'])
      expect(nav().findAll('[aria-current="page"]')).toHaveLength(0)
      blocker.setAttribute('open', '')
      blocker.dataset.closeBlocked = 'true'
      document.body.appendChild(blocker)
      await flushPromises()
      expect(more().findAll('button').every(row => row.attributes('disabled') !== undefined)).toBe(true)
      expect(nav().findAll('button').every(row => row.attributes('disabled') !== undefined)).toBe(true)
      await more().findAll('button')[1]!.trigger('click')
      expect(window.location.hash).toBe('#/locations')
      expect(wrapper.text()).toContain('Finish or cancel the current action')
      blocker.remove()
      await flushPromises()
      await more().findAll('button')[1]!.trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe('#/items')
      expect(wrapper.find('nav[aria-label="More destinations"]').exists()).toBe(false)
      await nav().findAll('button')[4]!.trigger('click')
      await flushPromises()
      expect(more().findAll('[aria-current="page"]').map(row => row.text())).toEqual(['Items'])
      await more().findAll('button')[2]!.trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe('#/labels')
      await nav().findAll('button')[4]!.trigger('click')
      await flushPromises()
      expect(more().findAll('[aria-current="page"]').map(row => row.text())).toEqual(['Labels'])
      await more().findAll('button')[3]!.trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe(settingsRoot + '/household')
      expect(wrapper.get('h1').text()).toBe('Household')
      await nav().findAll('button')[4]!.trigger('click')
      await flushPromises()
      expect(more().findAll('[aria-current="page"]').map(row => row.text())).toEqual(['Settings'])
    } finally { blocker.remove(); wrapper.unmount(); Object.defineProperty(window, 'innerWidth', width) }
  })

  it('focuses Find on desktop arrival and only explicit Find navigation on a phone', async () => {
    const width = Object.getOwnPropertyDescriptor(window, 'innerWidth')!
    try {
      for (const size of [1024, 390]) {
        Object.defineProperty(window, 'innerWidth', { configurable: true, value: size })
        const f = fixture()
        f.signIn()
        window.history.replaceState(null, '', '#/find')
        const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
        try {
          await flushPromises()
          const search = wrapper.get('#modern-search')
          expect(document.activeElement === search.element).toBe(size > 700)
          expect(wrapper.find('[aria-label="Home"]').exists()).toBe(false)
          await wrapper.get('a[aria-label="Comb home"]').trigger('click')
          await flushPromises()
          expect(wrapper.find('[aria-label="Home"]').exists()).toBe(true)
          await wrapper.get('nav[aria-label="Main navigation"]').findAll('button').find(button => button.text() === 'Find')!.trigger('click')
          await flushPromises()
          expect(window.location.hash).toBe('#/find')
          expect(document.activeElement).toBe(wrapper.get('#modern-search').element)
          expect(wrapper.find('[aria-label="Home"]').exists()).toBe(false)
          await wrapper.get('a[aria-label="Comb home"]').trigger('click')
          await flushPromises()
          await wrapper.get('nav[aria-label="Main navigation"]').findAll('button').find(button => button.text() === 'Pack')!.trigger('click')
          await flushPromises()
          expect(window.location.hash).toBe('#/pack')
          await wrapper.get('a[aria-label="Comb home"]').trigger('click')
          await flushPromises()
          const scan = wrapper.get(size > 700 ? '[aria-label="Scan label or barcode"]' : '.comb-nav-scan')
          await scan.trigger('click')
          await flushPromises()
          expect(window.location.hash).toBe('#/groups/' + session.groupId + '/find/scan')
          expect(wrapper.find('dialog[open] .local-label-lookup').exists()).toBe(true)
          expect(wrapper.find('dialog[open].local-modal--fullscreen-on-phone').exists()).toBe(true)
          expect(document.activeElement).toBe(wrapper.get('dialog [aria-label="Close dialog"]').element)
          expect(wrapper.find('#local-qr-code').exists()).toBe(size > 700)
          await wrapper.get('dialog [aria-label="Close dialog"]').trigger('click')
          await flushPromises()
          expect(document.activeElement).toBe(scan.element)
          const landingScan = wrapper.get('.comb-find-intro button')
          await landingScan.trigger('click')
          await wrapper.get('dialog').trigger('cancel')
          expect(document.activeElement).toBe(landingScan.element)
        } finally { wrapper.unmount() }
      }
    } finally { Object.defineProperty(window, 'innerWidth', width) }
  })

  it('shows the Find landing only for an empty Find, not while searching or viewing results', async () => {
    const f = fixture()
    f.signIn()
    f.dashboardArtwork([])
    window.history.replaceState(null, '', '#/find')
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      const landing = () => wrapper.find('[aria-label="Find landing"]')
      expect(landing().exists()).toBe(true)
      expect(wrapper.findAll('h1').map(heading => heading.text())).toEqual(['Find'])
      expect(landing().findAll('.comb-home-recents li')).toHaveLength(3)
      expect(landing().get('[aria-label="Browse by place"]').text()).toContain(room.name)
      let resolve!: (response: Response) => void
      f.delayBoxes(new Promise<Response>(done => { resolve = done }))
      await wrapper.get('#modern-search').setValue('Lantern')
      expect(landing().exists()).toBe(true) // typed, not submitted
      await wrapper.get('form.search-form').trigger('submit')
      await flushPromises()
      expect(landing().exists()).toBe(false)
      expect(wrapper.text()).toContain('Loading inventory…')
      resolve(json(page([box], new URL('https://fixture.test/?page=1&pageSize=24'))))
      await flushPromises()
      expect(landing().exists()).toBe(false)
      expect(wrapper.get('[aria-label="Item results"]').text()).toContain(item.name)
      await wrapper.get('#modern-search').setValue('')
      await wrapper.get('form.search-form').trigger('submit')
      await flushPromises()
      expect(landing().exists()).toBe(true)
      await landing().get('[data-recent-kind="container"]').trigger('click')
      await flushPromises()
      expect(landing().exists()).toBe(false)
      expect(wrapper.get('[aria-label="Selected box details"]').text()).toContain(box.label)
    } finally { wrapper.unmount() }
  })

  it('opens the existing scanner and a place from the empty Find landing', async () => {
    const f = fixture()
    f.signIn()
    window.history.replaceState(null, '', '#/find')
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    try {
      await flushPromises()
      const landing = () => wrapper.get('[aria-label="Find landing"]')
      expect(landing().find('.comb-home-recents').exists()).toBe(false)
      await landing().get('.local-scan-action').trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe('#/groups/' + session.groupId + '/find/scan')
      expect(wrapper.find('dialog[open] .local-label-lookup').exists()).toBe(true)
      await wrapper.get('dialog').trigger('cancel')
      expect(window.location.hash).toBe('#/find')
      expect(wrapper.find('dialog').exists()).toBe(false)
      await landing().get('.comb-place-card').trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe('#/groups/' + session.groupId + '/locations/' + room.id)
      expect(wrapper.get('[aria-label="Location details"]').text()).toContain(room.name)
      expect(wrapper.find('[aria-label="Find landing"]').exists()).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('does not show the Home welcome while the locations lookup is pending or failed', async () => {
    const f = fixture()
    f.signIn()
    let resolve!: (response: Response) => void
    f.delayLocations(new Promise<Response>(done => { resolve = done }))
    window.history.replaceState(null, '', '#/home')
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      expect(wrapper.get('[aria-label="Home"]').text()).not.toContain('Welcome to Comb')
      resolve(json({ code: 'UNAVAILABLE', message: 'Fixture unavailable' }, 503))
      await flushPromises()
      expect(wrapper.text()).toContain('Some location or item names could not be loaded')
      expect(wrapper.get('[aria-label="Home"]').text()).not.toContain('Welcome to Comb')
    } finally { wrapper.unmount() }
  })

  it('keeps the same shell and blocks the Home logo during a box edit before allowing navigation', async () => {
    const f = fixture()
    f.signIn()
    const link = '#/groups/' + session.groupId + '/boxes/' + box.id
    window.history.replaceState(null, '', link)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      const nav = wrapper.get('nav[aria-label="Main navigation"]').element
      const logo = wrapper.get('a[aria-label="Comb home"]')
      await wrapper.findAll('button').find(button => button.text() === 'Edit details')!.trigger('click')
      await logo.trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe(link + '/edit')
      expect(wrapper.find('.local-container-form').exists()).toBe(true)
      expect(wrapper.text()).toContain('Finish or cancel the current action before navigating.')
      expect(wrapper.get('nav[aria-label="Main navigation"]').element).toBe(nav)
      await wrapper.get('.local-container-form button.small-action').trigger('click')
      await flushPromises()
      await logo.trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe('#/home')
      expect(wrapper.get('h1').text()).toBe('Home')
      expect(wrapper.get('nav[aria-label="Main navigation"]').element).toBe(nav)
      expect(wrapper.findAll('.nav-link[aria-current="page"]').map(button => button.text())).toEqual(['Home'])
      expect(wrapper.text()).not.toContain('Finish or cancel the current action before navigating.')
    } finally { wrapper.unmount() }
  })

  it('holds the reload prompt during a box edit, shows it afterwards and leaves the failure to its caller', async () => {
    const f = fixture()
    f.signIn()
    window.history.replaceState(null, '', '#/groups/' + session.groupId + '/boxes/' + box.id)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      await wrapper.findAll('button').find(button => button.text() === 'Edit details')!.trigger('click')
      const failure = new Event('vite:preloadError', { cancelable: true })
      window.dispatchEvent(failure)
      await flushPromises()
      // Prevented, Vite would swallow the error and the scanner could not fall back.
      expect(failure.defaultPrevented).toBe(false)
      expect(wrapper.find('.comb-toast').exists()).toBe(false)
      await wrapper.get('.local-container-form button.small-action').trigger('click')
      await flushPromises()
      expect(wrapper.get('.comb-toast').text()).toContain('Comb was updated.')
      expect(wrapper.get('.comb-toast-action').text()).toBe('Reload')
      window.dispatchEvent(new Event('vite:preloadError'))
      await wrapper.get('[aria-label="Dismiss notification"]').trigger('click')
      expect(wrapper.find('.comb-toast').exists()).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('requires a session before loading inventory; signs in and shows real page metadata', async () => {
    const f = fixture()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(f.fetcher).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('Welcome to Comb.')
    await wrapper.get('#local-username').setValue('owner')
    await wrapper.get('#local-password').setValue('fixture password')
    await wrapper.get('form.local-login').trigger('submit')
    await flushPromises()
    expect(wrapper.find('#local-password').exists()).toBe(false)
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Camping tote')
    expect(wrapper.text()).toContain('25 boxes')
    expect(wrapper.text()).toContain('Unlabelled')
    await wrapper.get('nav[aria-label="All boxes pages"] button:last-child').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Page 2 of 2')
    expect(f.fetcher.mock.calls.some(([request]) => new URL((request as Request).url).searchParams.get('page') === '2')).toBe(true)
    wrapper.unmount()
  })

  it('restores session and finds descriptive boxes without any recorded item matches', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.get('#modern-search').setValue('yellow')
    await wrapper.get('form[role="search"]').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('No recorded item placements matched.')
    expect(wrapper.text()).toContain('Matching boxes')
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('yellow lid')
    expect(wrapper.text()).toContain('Contents unknown')
    expect(wrapper.text()).toContain('Garage shelf')
    expect(wrapper.text()).toContain('does not establish that the box is empty')
    await wrapper.get('.back').trigger('click')
    await wrapper.get('#modern-search').setValue('Lantern')
    await wrapper.get('form[role="search"]').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.results-list').text()).toContain('Box 42 · Garage shelf')
    wrapper.unmount()
  })

  it('clears inventory on expiry even when a concurrent response returns later', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    let resolve!: (value: Response) => void
    f.delayBoxes(new Promise<Response>(done => { resolve = done }))
    f.expireSearch()
    await wrapper.get('#modern-search').setValue('Lantern')
    await wrapper.get('form[role="search"]').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Your session ended')
    expect(wrapper.text()).not.toContain('Camping tote')
    resolve(json({ data: [box], meta: { requestId: 'late', page: 1, pageSize: 24, totalCount: 1 } }))
    await flushPromises()
    expect(wrapper.text()).not.toContain('Camping tote')
    expect(wrapper.find('#local-password').exists()).toBe(true)
    wrapper.unmount()
  })

  it('does not claim failed sign-out succeeded, and rechecks the session', async () => {
    const f = fixture()
    f.signIn()
    f.failLogout()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    const key = 'comb.packing.session.v1:' + session.accountId + ':other-group:old'
    localStorage.setItem(key, '{}')
    await wrapper.get('[aria-label="Account options"]').trigger('click')
    await wrapper.get('.local-signout').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Sign-out could not be confirmed')
    expect(localStorage.getItem(key)).toBe('{}')
    expect(wrapper.text()).not.toContain('Camping tote')
    expect(wrapper.find('#local-password').exists()).toBe(false)
    await wrapper.get('button.local-primary').trigger('click')
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Camping tote')
    localStorage.removeItem(key)
    wrapper.unmount()
  })

  it('clears the workspace after successful sign-out and does not read inventory when session check fails', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    const firstKey = 'comb.packing.session.v1:' + session.accountId + ':' + session.groupId + ':old'
    const secondKey = 'comb.packing.session.v1:' + session.accountId + ':another-group:old'
    const otherKey = 'comb.packing.session.v1:other-account:other-group:old'
    for (const key of [firstKey, secondKey, otherKey]) localStorage.setItem(key, '{}')
    await wrapper.get('[aria-label="Account options"]').trigger('click')
    await wrapper.get('.local-signout').trigger('click')
    await flushPromises()
    expect(localStorage.getItem(firstKey)).toBeNull()
    expect(localStorage.getItem(secondKey)).toBeNull()
    expect(localStorage.getItem(otherKey)).toBe('{}')
    localStorage.removeItem(otherKey)
    expect(wrapper.text()).not.toContain('Camping tote')
    expect(wrapper.find('#local-password').exists()).toBe(true)
    wrapper.unmount()
    const unavailable = fixture()
    unavailable.failSession()
    const next = mount(LocalApp, { props: { api: unavailable.api } })
    await flushPromises()
    expect(next.text()).toContain('Unable to check your session')
    expect(unavailable.fetcher).toHaveBeenCalledTimes(1)
    expect(next.find('#local-password').exists()).toBe(false)
    next.unmount()
  })
})


describe('shareable creation entries', () => {
  it('opens blank creation forms after sign-in, guards navigation, and cancels without writes', async () => {
    const f = fixture()
    const prefix = '#/groups/' + session.groupId
    const cases = [
      { resource: 'boxes', parent: '#/pack', title: 'Add a box', input: '#box-label' },
      { resource: 'locations', parent: '#/locations', title: 'Add location', input: '#reference-name' },
      { resource: 'items', parent: '#/items', title: 'Add catalogue item', input: '#reference-name' },
    ]
    for (const [index, entry] of cases.entries()) {
      const link = prefix + '/' + entry.resource + '/new'
      window.history.replaceState(null, '', link)
      const wrapper = mount(LocalApp, { props: { api: f.api } })
      await flushPromises()
      if (index === 0) {
        expect(wrapper.find('dialog[open]').exists()).toBe(false)
        await wrapper.get('#local-username').setValue('owner')
        await wrapper.get('#local-password').setValue('fixture password')
        await wrapper.get('.local-login').trigger('submit')
        await flushPromises()
      }
      expect(wrapper.get('dialog[open]').text()).toContain(entry.title)
      expect(window.location.hash).toBe(link)
      expect((wrapper.get(entry.input).element as HTMLInputElement).value).toBe('')
      await wrapper.get(entry.input).setValue('Private draft')
      expect(window.location.hash).toBe(link)
      window.history.replaceState(null, '', '#/find')
      window.dispatchEvent(new PopStateEvent('popstate'))
      await flushPromises()
      expect(window.location.hash).toBe(link)
      expect((wrapper.get(entry.input).element as HTMLInputElement).value).toBe('Private draft')
      await wrapper.get('dialog[open]').trigger('cancel')
      await flushPromises()
      expect(wrapper.find('dialog[open]').exists()).toBe(false)
      expect(window.location.hash).toBe(entry.parent)
      wrapper.unmount()
      window.history.replaceState(null, '', link)
      const reload = mount(LocalApp, { props: { api: f.api } })
      await flushPromises()
      expect((reload.get(entry.input).element as HTMLInputElement).value).toBe('')
      reload.unmount()
    }
    expect(f.fetcher.mock.calls.every(([request]) => {
      const url = new URL((request as Request).url)
      return (request as Request).method === 'GET' || !url.pathname.startsWith(base)
    })).toBe(true)
  })

  it('rejects foreign household and unsupported creation parameters', async () => {
    const f = fixture()
    f.signIn()
    for (const [hash, message] of [
      ['#/groups/' + room.id + '/boxes/new', 'different household'],
      ['#/groups/' + session.groupId + '/items/new?name=private', 'not valid'],
    ]) {
      window.history.replaceState(null, '', hash)
      const wrapper = mount(LocalApp, { props: { api: f.api } })
      await flushPromises()
      expect(wrapper.text()).toContain(message)
      expect(wrapper.find('dialog[open]').exists()).toBe(false)
      wrapper.unmount()
    }
  })
})

describe('authenticated container forms', () => {
  it('creates a descriptive box without assessing QR status and retries an uncertain create with identical body and key', async () => {
    const f = fixture()
    f.signIn()
    f.loseCreate()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('button.local-primary').trigger('click')
    const createLink = '#/groups/' + session.groupId + '/boxes/new'
    expect(window.location.hash).toBe(createLink)
    await wrapper.get('#box-label').setValue('Inherited kitchen supplies')
    await wrapper.get('#box-location').trigger('focus')
    await wrapper.findAll('[role="option"]').find(option => option.text().includes(room.name))!.trigger('click')
    await wrapper.get('.local-container-form button.text-button').trigger('click')
    await wrapper.get('#box-body-color').setValue('black')
    await wrapper.get('#box-lid-color').setValue('yellow')
    expect(wrapper.find('#box-qr-status').exists()).toBe(false)
    expect(wrapper.find('.local-container-form select').exists()).toBe(false)
    const size = wrapper.get('[role="group"][aria-label="Relative size"]')
    expect(size.get('[aria-pressed="true"]').text()).toBe('Not recorded')
    await size.findAll('button').find(button => button.text() === 'Large')!.trigger('click')
    const knowledge = wrapper.get('[role="group"][aria-label="Contents knowledge"]')
    expect(knowledge.get('[aria-pressed="true"]').text()).toBe('Not assessed')
    await knowledge.findAll('button').find(button => button.text() === 'Unknown')!.trigger('click')
    expect(knowledge.get('[aria-pressed="true"]').text()).toBe('Unknown')
    await wrapper.get('.local-container-form form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Creation could not be confirmed')
    expect(window.location.hash).toBe(createLink)
    expect(wrapper.get('dialog[open] [aria-label="Close dialog"]').attributes('disabled')).toBeDefined()
    await wrapper.get('dialog[open]').trigger('cancel')
    expect(wrapper.find('dialog[open]').exists()).toBe(true)
    expect(wrapper.get('fieldset').attributes('disabled')).toBeDefined()
    expect(wrapper.get('.local-container-form button[type="submit"]').text()).toBe('Retry same request')
    await wrapper.get('.local-container-form form').trigger('submit')
    await flushPromises()
    const posts = f.fetcher.mock.calls.map(([request]) => request as Request).filter(request =>
      request.method === 'POST' && new URL(request.url).pathname === base + '/containers')
    expect(posts).toHaveLength(2)
    expect(posts[0].headers.get('Idempotency-Key')).toBeTruthy()
    expect(posts[1].headers.get('Idempotency-Key')).toBe(posts[0].headers.get('Idempotency-Key'))
    const first = await posts[0].json()
    expect(await posts[1].json()).toEqual(first)
    expect(first).toMatchObject({ label: 'Inherited kitchen supplies', locationId: room.id,
      bodyColor: 'black', lidColor: 'yellow', size: 'large', contentsStatus: 'unknown' })
    expect(first).not.toHaveProperty('qrStatus')
    expect(first).not.toHaveProperty('number')
    expect(wrapper.get('[aria-label="Selected box details"]').text()).toContain('Inherited kitchen supplies')
    expect(window.location.hash).toMatch(new RegExp('^#/groups/' + session.groupId + '/boxes/[0-9a-f-]+$'))
    wrapper.unmount()
  })

  it('sends only changed metadata, including explicit null clearing, with the displayed version', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    await wrapper.get('[aria-label="Selected box details"] button.small-action').trigger('click')
    expect(wrapper.find('#box-location').exists()).toBe(false)
    expect(wrapper.find('#box-qr-status').exists()).toBe(false)
    await wrapper.get('#box-lid-color').setValue('')
    await wrapper.get('#box-label').setValue('Renamed tote')
    await wrapper.get('.local-container-form form').trigger('submit')
    await flushPromises()
    const patches = f.fetcher.mock.calls.map(([request]) => request as Request).filter(request => request.method === 'PATCH')
    expect(patches).toHaveLength(1)
    expect(patches[0].headers.get('If-Match')).toBe('"1"')
    expect(patches[0].headers.get('Idempotency-Key')).toBeNull()
    expect(await patches[0].json()).toEqual({ label: 'Renamed tote', lidColor: null })
    expect(wrapper.get('[aria-label="Selected box details"]').text()).toContain('Renamed tote')
    wrapper.unmount()
  })

  it('keeps the box visible with addressable short actions and restores focus on close', async () => {
    const f = fixture()
    f.signIn()
    const link = '#/groups/' + session.groupId + '/boxes/' + box.id
    window.history.replaceState(null, '', link)
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    const detail = () => wrapper.get('[aria-label="Selected box details"]')
    const open = async (name: string, action: string) => {
      const button = detail().findAll('button').find(button => button.text() === name)!
      ;(button.element as HTMLButtonElement).focus()
      await button.trigger('click')
      await flushPromises()
      expect(wrapper.get('dialog[open]').attributes('aria-modal')).toBe('true')
      expect(detail().text()).toContain('Camping tote')
      expect(window.location.hash).toBe(link + '/' + action)
      return button
    }
    const trigger = await open('Edit details', 'edit')
    await wrapper.get('#box-label').setValue('Unsaved draft')
    await wrapper.get('dialog[open]').trigger('cancel')
    await flushPromises()
    expect(wrapper.find('dialog[open]').exists()).toBe(false)
    expect(document.activeElement).toBe(trigger.element)
    expect(detail().text()).not.toContain('Unsaved draft')
    expect(window.location.hash).toBe(link)
    await open('Move box', 'move')
    await wrapper.get('dialog[open] [aria-label="Close dialog"]').trigger('click')
    expect(window.location.hash).toBe(link)
    await open('Print QR label', 'print-label')
    expect(wrapper.find('dialog[open] [aria-label="QR label preview"]').exists()).toBe(true)
    await wrapper.get('dialog[open]').trigger('cancel')
    expect(wrapper.find('dialog[open]').exists()).toBe(false)
    expect(window.location.hash).toBe(link)
    expect(f.fetcher.mock.calls.filter(([request]) => (request as Request).method === 'PATCH')).toHaveLength(0)
    wrapper.unmount()
  })

  it('blocks stale edits until explicit review; does not retry with a newer version', async () => {
    const f = fixture()
    f.signIn()
    f.staleEdit()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    await wrapper.get('[aria-label="Selected box details"] button.small-action').trigger('click')
    await wrapper.get('#box-label').setValue('Conflicting name')
    await wrapper.get('.local-container-form form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('This box changed since you opened it')
    expect(wrapper.get('dialog[open] [aria-label="Close dialog"]').attributes('disabled')).toBeDefined()
    await wrapper.get('dialog[open]').trigger('cancel')
    expect(wrapper.find('dialog[open]').exists()).toBe(true)
    expect(wrapper.find('.local-container-form button[type="submit"]').exists()).toBe(false)
    await wrapper.get('.local-container-form button.small-action').trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="Selected box details"]').text()).toContain('Updated elsewhere')
    expect(f.fetcher.mock.calls.filter(([request]) => (request as Request).method === 'PATCH')).toHaveLength(1)
    wrapper.unmount()
  })

  it('clears the form and returns to sign-in on an unauthorized save', async () => {
    const f = fixture()
    f.signIn()
    f.expireWrite()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('button.local-primary').trigger('click')
    await wrapper.get('#box-label').setValue('Private draft')
    await wrapper.get('.local-container-form form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Your session ended')
    expect(wrapper.find('#box-label').exists()).toBe(false)
    expect(wrapper.find('#local-password').exists()).toBe(true)
    wrapper.unmount()
  })
})


describe('location and catalogue management', () => {
  it('creates a nested location using the same action key after an uncertain response and refreshes box choices', async () => {
    const f = fixture()
    f.signIn()
    f.loseReferenceCreate()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Locations')!.trigger('click')
    await flushPromises()
    await wrapper.get('.local-reference-manager button.local-primary').trigger('click')
    const createLink = '#/groups/' + session.groupId + '/locations/new'
    expect(window.location.hash).toBe(createLink)
    await wrapper.get('#reference-name').setValue('Upper shelf')
    await wrapper.get('[aria-label="Location hierarchy"]').findAll('button')[1]!.trigger('click')
    await wrapper.get('#reference-parent').trigger('focus')
    await wrapper.findAll('[role="option"]').find(option => option.text() === room.name)!.trigger('click')
    await wrapper.get('.local-reference-manager form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Creation could not be confirmed')
    expect(window.location.hash).toBe(createLink)
    await wrapper.get('dialog[open]').trigger('cancel')
    expect(wrapper.find('dialog[open]').exists()).toBe(true)
    expect(wrapper.get('fieldset').attributes('disabled')).toBeDefined()
    await wrapper.get('.local-reference-manager form').trigger('submit')
    await flushPromises()
    const posts = f.fetcher.mock.calls.map(([request]) => request as Request).filter(request =>
      request.method === 'POST' && new URL(request.url).pathname === base + '/locations')
    expect(posts).toHaveLength(2)
    expect(posts[0].headers.get('Idempotency-Key')).toBeTruthy()
    expect(posts[0].headers.get('Idempotency-Key')).toBe(posts[1].headers.get('Idempotency-Key'))
    expect(await posts[0].json()).toEqual({ name: 'Upper shelf', parentId: room.id })
    expect(await posts[1].json()).toEqual({ name: 'Upper shelf', parentId: room.id })
    expect(wrapper.get('.local-reference-manager').text()).toContain('Upper shelf')
    expect(window.location.hash).toBe('#/locations')
    await wrapper.get('.local-reference-manager button.text-button').trigger('click')
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('button.local-primary').trigger('click')
    await wrapper.get('#box-location').trigger('focus')
    expect(wrapper.findAll('[role="option"]').map(option => option.text())).toContain('Garage shelf / Upper shelf')
    wrapper.unmount()
  })

  it('renames a location without changing its parent or moving inventory', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Locations')!.trigger('click')
    await flushPromises()
    await wrapper.get('.local-reference-manager li button').trigger('click')
    expect(window.location.hash).toBe('#/groups/' + session.groupId + '/locations/' + room.id + '/edit')
    expect(wrapper.find('#reference-parent').exists()).toBe(false)
    await wrapper.get('#reference-name').setValue('Garage rack')
    await wrapper.get('.local-reference-manager form').trigger('submit')
    await flushPromises()
    const patch = f.fetcher.mock.calls.map(([request]) => request as Request).find(request => request.method === 'PATCH')!
    expect(patch.headers.get('If-Match')).toBe('"1"')
    expect(await patch.json()).toEqual({ name: 'Garage rack' })
    expect(window.location.hash).toBe('#/locations')
    expect(wrapper.get('.local-reference-manager').text()).toContain('Garage rack')
    wrapper.unmount()
  })

  it('creates an item definition with a leading-zero barcode and edits only changed fields', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Items')!.trigger('click')
    await flushPromises()
    await wrapper.get('.local-reference-manager button.local-primary').trigger('click')
    expect(window.location.hash).toBe('#/groups/' + session.groupId + '/items/new')
    await wrapper.get('#reference-name').setValue('Spare cable')
    await wrapper.get('#reference-upc').setValue('000123')
    await wrapper.get('#reference-category').setValue('Electronics')
    await wrapper.get('.local-reference-manager form').trigger('submit')
    await flushPromises()
    const create = f.fetcher.mock.calls.map(([request]) => request as Request).find(request =>
      request.method === 'POST' && new URL(request.url).pathname === base + '/catalogue-items')!
    expect(await create.json()).toEqual({ name: 'Spare cable', upc: '000123', category: 'Electronics' })
    expect(window.location.hash).toBe('#/items')
    expect(create.headers.get('Idempotency-Key')).toBeTruthy()
    const row = wrapper.findAll('.local-reference-manager li').find(value => value.text().includes('Spare cable'))!
    expect(row.text()).toContain('UPC 000123')
    await row.findAll('button').find(button => button.text() === 'Edit')!.trigger('click')
    await wrapper.get('#reference-category').setValue('')
    await wrapper.get('.local-reference-manager form').trigger('submit')
    await flushPromises()
    const patch = f.fetcher.mock.calls.map(([request]) => request as Request).find(request => request.method === 'PATCH')!
    expect(patch.headers.get('If-Match')).toBe('"1"')
    expect(await patch.json()).toEqual({ category: null })
    expect(wrapper.text()).toContain('UPC 000123')
    wrapper.unmount()
  })

  it('requires review after a stale catalogue edit rather than retrying with a new version', async () => {
    const f = fixture()
    f.signIn()
    f.staleReferenceEdit()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Items')!.trigger('click')
    await flushPromises()
    await wrapper.findAll('.local-reference-manager li button').find(button => button.text() === 'Edit')!.trigger('click')
    await wrapper.get('#reference-name').setValue('Conflicting name')
    await wrapper.get('.local-reference-manager form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Review the current record before editing again')
    expect(wrapper.find('.local-reference-manager button[type="submit"]').exists()).toBe(false)
    await wrapper.findAll('.local-reference-manager form button').find(button => button.text() === 'Review existing records')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Edited elsewhere')
    expect(f.fetcher.mock.calls.filter(([request]) => (request as Request).method === 'PATCH')).toHaveLength(1)
    wrapper.unmount()
  })
})


describe('first Mac feedback', () => {
  // jsdom has no image decoder or canvas encoder. Keep the real preparation
  // and HTTP code, substituting only the browser primitives.
  function mockPhotoBrowser() {
    let selected: File
    const decode = vi.fn(async (file: File) => {
      selected = file
      return { width: 4000, height: 3000, close: vi.fn() }
    })
    vi.stubGlobal('createImageBitmap', decode)
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
      fillRect: vi.fn(), drawImage: vi.fn(),
    } as unknown as ReturnType<HTMLCanvasElement['getContext']>)
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(callback => {
      const blob = new Blob(['fixture'], { type: 'image/jpeg' })
      Object.defineProperty(blob, 'arrayBuffer', { value: () => selected.arrayBuffer() })
      callback(blob)
    })
    return decode
  }

  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals() })
  it('uploads more than four item photos and reuses one image for a room and box without copying it', async () => {
    mockPhotoBrowser()
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    const nav = async (name: string) => {
      await wrapper.findAll('.nav-link').find(button => button.text() === name)!.trigger('click')
      await flushPromises()
    }
    await nav('Items')
    await wrapper.get('.item-name-link').trigger('click')
    await flushPromises()
    const panel = () => wrapper.get('[aria-label="Item photos"]')
    expect(panel().text()).toContain('No item photo available')
    const upload = async (number: number) => {
      await panel().get('[aria-label="Add photo"]').trigger('click')
      await panel().get('#media-title').setValue('Photo ' + number)
      const file = new File(['fixture'], 'item.jpg', { type: 'image/jpeg' })
      Object.defineProperty(file, 'arrayBuffer', { value: async () => new Uint8Array([255, 216, number, 255, 217]).buffer })
      const input = panel().get('#media-file')
      Object.defineProperty(input.element, 'files', { configurable: true, value: [file] })
      await input.trigger('change')
      await panel().findAll('button').find(button => button.text() === 'Upload photo')!.trigger('click')
      await flushPromises()
    }
    for (let n = 1; n <= 5; n++) await upload(n)
    expect(panel().get('.item-photo-count').attributes('aria-label')).toContain('of 5 photos')
    expect(panel().get('.item-photo-count').text()).toBe('5 / 5')
    expect(panel().findAll('.media-thumbnail-strip img')).toHaveLength(5)
    await panel().get('[aria-label="View photo: Photo 1"]').trigger('click')
    await flushPromises()
    const first = panel().get('.item-photo-main img').attributes('src')
    expect(panel().findAll('button[aria-label="Add photo"]')).toHaveLength(1)
    expect(panel().findAll('button').some(button => ['Add photograph', 'Manage selected photo'].includes(button.text()))).toBe(false)
    await panel().get('[aria-label="Next photo"]').trigger('click')
    await flushPromises()
    expect(panel().get('.item-photo-count').text()).toBe('2 / 5')
    await panel().get('[aria-label="Previous photo"]').trigger('click')
    await flushPromises()
    expect(panel().get('.item-photo-count').text()).toBe('1 / 5')
    await panel().get('[aria-label="Edit selected photo"]').trigger('click')
    await panel().findAll('button').find(button => button.text() === 'Remove photo')!.trigger('click')
    await flushPromises()
    expect(panel().get('.item-photo-count').attributes('aria-label')).toContain('of 4 photos')
    expect(panel().get('.item-photo-count').text()).toBe('1 / 4')
    expect(panel().find('[aria-label="View photo: Photo 1"]').exists()).toBe(false)
    await nav('Locations')
    await wrapper.findAll('.local-location-tree button').find(button => button.text() === 'Details')!.trigger('click')
    await flushPromises()
    const roomPanel = () => wrapper.get('[aria-label="Room image"]')
    await roomPanel().findAll('button').find(button => button.text() === 'Choose room image')!.trigger('click')
    await flushPromises()
    expect(roomPanel().findAll('.shared-media-grid button')[0].text()).toContain('Garage')
    await roomPanel().findAll('.shared-media-grid button').find(button => button.text().includes('Photo 1'))!.trigger('click')
    await roomPanel().findAll('button').find(button => button.text() === 'Save image')!.trigger('click')
    await flushPromises()
    expect(roomPanel().get('img.room-gallery-hero').attributes('src')).toBe(first)
    await nav('Pack')
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    const boxPanel = () => wrapper.get('[aria-label="Box photos"]')
    await boxPanel().get('[aria-label="Add photo"]').trigger('click')
    await boxPanel().findAll('button').find(button => button.text() === 'Choose from library')!.trigger('click')
    await flushPromises()
    const beforeAttach = f.fetcher.mock.calls.filter(([request]) => (request as Request).method === 'PATCH').length
    await boxPanel().findAll('.shared-media-grid button').find(button => button.text().includes('Photo 1'))!.trigger('click')
    await flushPromises()
    expect(f.fetcher.mock.calls.filter(([request]) => (request as Request).method === 'PATCH')).toHaveLength(beforeAttach)
    await boxPanel().findAll('button').find(button => button.text() === 'Attach selected photo')!.trigger('click')
    await flushPromises()
    expect(boxPanel().get('.item-photo-main img').attributes('src')).toBe(first)
    expect(wrapper.get('.box-overview [aria-label="Box photos"] .item-photo-count').text()).toBe('1 / 1')
    const requests = f.fetcher.mock.calls.map(([request]) => request as Request).filter(request => request.method === 'PATCH')
    expect(requests.slice(0, 6).map(request => request.headers.get('If-Match'))).toEqual(['"1"', '"2"', '"3"', '"4"', '"5"', '"6"'])
    const roomChoice = await requests[6].json()
    const boxChoice = await requests[7].json()
    expect(roomChoice.action).toBe('select')
    expect(boxChoice.action).toBe('attach')
    expect(roomChoice.mediaId).toBe(boxChoice.mediaId)
    wrapper.unmount()
  })

  it('restores exact stock action links after authentication and requires explicit submission', async () => {
    const f = fixture()
    f.individualPlacement()
    f.omitStockPage(true)
    const parent = '#/groups/' + session.groupId + '/items/' + item.id + '/stock/' + placement.id
    for (const [index, operation] of ['move', 'asset', 'purchase', 'consume'].entries()) {
      window.history.replaceState(null, '', parent + '/' + operation)
      const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
      await flushPromises()
      if (index === 0) {
        expect(wrapper.find('dialog[open]').exists()).toBe(false)
        await wrapper.get('#local-username').setValue('owner')
        await wrapper.get('#local-password').setValue('fixture password')
        await wrapper.get('.local-login').trigger('submit')
        await flushPromises()
      }
      expect(wrapper.get('[aria-label="Selected stock record"]').isVisible()).toBe(true)
      const dialog = wrapper.get('dialog[open]')
      expect(dialog.text()).toContain(operation === 'move' ? 'Move items' :
        operation === 'asset' ? 'Serial & model' : operation === 'consume' ? 'Consume stock' : 'Purchase & warranty')
      if (operation === 'purchase') expect(dialog.text()).toContain('Saved for this one item.')
      window.history.replaceState(null, '', '#/find')
      window.dispatchEvent(new PopStateEvent('popstate'))
      await flushPromises()
      expect(window.location.hash).toBe(parent + '/' + operation)
      await dialog.trigger('cancel')
      await flushPromises()
      expect(wrapper.find('dialog[open]').exists()).toBe(false)
      expect(window.location.hash).toBe(parent)
      expect(wrapper.get('[aria-label="Selected stock record"]').isVisible()).toBe(true)
      wrapper.unmount()
    }
    expect(f.fetcher.mock.calls.every(([request]) => {
      const url = new URL((request as Request).url)
      return (request as Request).method === 'GET' || !url.pathname.startsWith(base) ||
        url.pathname === base + '/recent-views'
    })).toBe(true)
  })

  it('does not open a stock editor for an unavailable or ineligible placement', async () => {
    const f = fixture()
    f.signIn()
    const parent = '#/groups/' + session.groupId + '/items/' + item.id + '/stock/'
    for (const [id, operation, message] of [[placement.id, 'purchase', 'requires one recorded unit'],
      [room.id, 'move', 'Stock record could not be opened']]) {
      window.history.replaceState(null, '', parent + id + '/' + operation)
      const wrapper = mount(LocalApp, { props: { api: f.api } })
      await flushPromises()
      expect(wrapper.text()).toContain(message)
      expect(wrapper.find('dialog[open]').exists()).toBe(false)
      expect(window.location.hash).toBe(parent + id)
      wrapper.unmount()
    }
    f.exactStockQuantity(0)
    const link = parent + placement.id
    window.history.replaceState(null, '', link + '/move')
    const empty = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(empty.text()).toContain('Moving requires a positive recorded quantity')
    expect(empty.find('dialog[open]').exists()).toBe(false)
    expect(window.location.hash).toBe(link)
    empty.unmount()
    window.history.replaceState(null, '', link + '/asset')
    const emptyAsset = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(emptyAsset.text()).toContain('Identifying requires a positive recorded quantity')
    expect(emptyAsset.find('dialog[open]').exists()).toBe(false)
    expect(window.location.hash).toBe(link)
    emptyAsset.unmount()
    window.history.replaceState(null, '', link + '/consume')
    const emptyConsume = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(emptyConsume.text()).toContain('Consumption requires positive, non-asset stock')
    expect(emptyConsume.find('dialog[open]').exists()).toBe(false)
    expect(window.location.hash).toBe(link)
    emptyConsume.unmount()
    f.mismatchedStockItem()
    window.history.replaceState(null, '', link + '/move')
    const mismatch = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(mismatch.text()).toContain('Stock record could not be opened')
    expect(mismatch.find('dialog[open]').exists()).toBe(false)
    expect(window.location.hash).toBe(link)
    mismatch.unmount()
    expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET' ||
      new URL((request as Request).url).pathname === base + '/recent-views')).toBe(true)
  })

  it('opens the same shareable movement link from Find and returns to the search results', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.get('#modern-search').setValue('Lantern')
    await wrapper.get('form[role="search"]').trigger('submit')
    await flushPromises()
    const results = wrapper.get('[aria-label="Item results"]')
    await results.findAll('button').find(button => button.text() === 'Move items')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe('#/groups/' + session.groupId + '/items/' + item.id + '/stock/' + placement.id + '/move')
    await wrapper.get('dialog[open]').trigger('cancel')
    await flushPromises()
    // Searching from Home enters Find; cancelling movement returns to those results.
    expect(window.location.hash).toBe('#/find')
    expect(wrapper.get('[aria-label="Item results"]').text()).toContain('Lantern')
    wrapper.unmount()
  })

  it('opens the exact stock record from the catalogue and restores a shared link after refresh', async () => {
    const f = fixture()
    f.signIn()
    const parent = '#/groups/' + session.groupId + '/items/' + item.id
    const link = parent + '/stock/' + placement.id
    window.history.replaceState(null, '', parent)
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    await wrapper.get('.item-stock-row .stock-primary').trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(link)
    const assertStock = (view: typeof wrapper) => {
      const detail = view.get('[aria-label="Selected stock record"]')
      expect(detail.isVisible()).toBe(true)
      expect(detail.text()).toContain('Camping tote')
      expect(detail.text()).toContain('Garage shelf')
      expect(detail.text()).toContain('2')
      expect(detail.element.closest('template')).toBeNull()
    }
    assertStock(wrapper)
    wrapper.unmount()
    // The exact link must work even when the target is absent from the
    // catalogue's current results page.
    f.omitStockPage(true)
    const reload = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    assertStock(reload)
    expect(f.fetcher.mock.calls.some(([request]) => new URL((request as Request).url).pathname === base + '/placements/' + placement.id)).toBe(true)
    await reload.get('[aria-label="Selected stock record"] button[aria-label="Back to all stock"]').trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent)
    expect(reload.get('[aria-label="Item stock places"]').isVisible()).toBe(true)
    reload.unmount()
    window.history.replaceState(null, '', parent + '/stock/' + room.id)
    const missing = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    const missingDetail = missing.get('[aria-label="Selected stock record"]')
    expect(missingDetail.text()).toContain('Stock record could not be opened')
    expect(missingDetail.text()).not.toContain('Camping tote')
    expect(missingDetail.findAll('button').some(button => button.text() === 'Move items')).toBe(false)
    missing.unmount()
    expect(f.fetcher.mock.calls.every(([request]) => {
      const url = new URL((request as Request).url)
      return (request as Request).method === 'GET' || !url.pathname.startsWith(base) ||
        url.pathname === base + '/recent-views'
    })).toBe(true)
  })

  it('presents catalogue aggregate separately from exact stock in the photo-led detail layout', async () => {
    const f = fixture()
    f.signIn()
    const parent = '#/groups/' + session.groupId + '/items/' + item.id
    window.history.replaceState(null, '', parent)
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    const overview = () => wrapper.get('.item-overview')
    expect(overview().get('[aria-label="Item photos"]').isVisible()).toBe(true)
    expect(overview().get('[aria-label="Catalogue summary"]').text()).toContain('Total recorded quantity')
    expect(overview().get('[aria-label="Catalogue summary"] .item-quantity-value').text()).toBe('2')
    expect(overview().get('h1').text()).toContain('2 recorded')
    expect(overview().find('[aria-label="Stock actions"]').exists()).toBe(false)
    f.exactStockQuantity(1)
    await wrapper.get('.item-stock-row .stock-primary').trigger('click')
    await flushPromises()
    const selected = () => overview().get('[aria-label="Selected stock record"]')
    expect(selected().isVisible()).toBe(true)
    expect(selected().get('.item-quantity-value').text()).toBe('1')
    expect(overview().get('h1').text()).toContain('1 recorded')
    expect(selected().text()).toContain('2 recorded across all stock')
    expect(selected().text()).toContain('Garage shelf')
    expect(selected().get('[aria-label="Stock actions"]').findAll('button').map(button => button.text()))
      .toEqual(['Move items', 'Consume stock', 'Open box', 'Serial & model', 'Purchase & warranty', 'Batch & intended use'])
    expect(overview().find('[aria-label="Catalogue summary"]').exists()).toBe(false)
    expect(wrapper.findAll('button').some(button => ['Consume', 'Allocate for sale', 'Print label'].includes(button.text()))).toBe(false)
    expect(window.location.hash).toBe(parent + '/stock/' + placement.id)
    await selected().findAll('button').find(button => button.text() === 'Consume stock')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent + '/stock/' + placement.id + '/consume')
    expect(wrapper.get('dialog[open]').text()).toContain('Remaining after consumption: 0')
    await wrapper.get('dialog[open]').trigger('cancel')
    await flushPromises()
    expect(window.location.hash).toBe(parent + '/stock/' + placement.id)
    expect(selected().get('.item-quantity-value').text()).toBe('1')
    await selected().findAll('button').find(button => button.text() === 'Move items')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('dialog[open]').exists()).toBe(true)
    expect(overview().get('h1').element.closest('template')).toBeNull()
    await wrapper.get('dialog[open]').trigger('cancel')
    expect(window.location.hash).toBe(parent + '/stock/' + placement.id)
    expect(selected().get('.item-quantity-value').text()).toBe('1')
    await selected().get('[aria-label="Back to all stock"]').trigger('click')
    await flushPromises()
    expect(overview().get('[aria-label="Catalogue summary"] .item-quantity-value').text()).toBe('2')
    expect(window.location.hash).toBe(parent)
    expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET' ||
      new URL((request as Request).url).pathname === base + '/recent-views')).toBe(true)
    wrapper.unmount()
  })

  it('renders item detail in ordinary DOM, not an inert HTML template, on navigation and direct entry', async () => {
    const f = fixture()
    f.signIn()
    const link = '#/groups/' + session.groupId + '/items/' + item.id
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Items')!.trigger('click')
    await flushPromises()
    await wrapper.get('.item-name-link').trigger('click')
    await flushPromises()
    const assertRendered = (view: typeof wrapper) => {
      const detail = view.get('[aria-label="Item information"]')
      // jsdom may expose programmatically inserted children of an HTML
      // template to selectors/text checks even though browsers do not paint
      // them. Verify the actual rendered DOM structure as well.
      expect(detail.element.querySelector('template')).toBeNull()
      const heading = detail.get('h1')
      expect(heading.element.closest('template')).toBeNull()
      expect(heading.element.isConnected).toBe(true)
      expect(heading.isVisible()).toBe(true)
      expect(heading.text()).toContain('Lantern')
      expect(heading.text()).toContain('2 recorded')
      expect(detail.get('[aria-label="Item stock places"]').isVisible()).toBe(true)
      expect(detail.get('.item-stock-row').isVisible()).toBe(true)
    }
    assertRendered(wrapper)
    expect(window.location.hash).toBe(link)
    const detail = wrapper.get('[aria-label="Item information"]')
    await detail.findAll('button').find(button => button.text() === 'Edit description & notes')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('dialog[open]').isVisible()).toBe(true)
    expect(detail.element.querySelector('template')).toBeNull()
    expect(detail.get('h1').element.closest('template')).toBeNull()
    await wrapper.get('dialog[open]').trigger('cancel')
    await flushPromises()
    assertRendered(wrapper)
    expect(window.location.hash).toBe(link)
    wrapper.unmount()
    const reload = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    assertRendered(reload)
    reload.unmount()
  })

  it('opens item information by identity with real stock context and explicit metadata edit', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Items')!.trigger('click')
    await flushPromises()
    await wrapper.get('.item-name-link').trigger('click')
    await flushPromises()
    const detail = () => wrapper.get('[aria-label="Item information"]')
    expect(detail().text()).toContain('Lantern')
    expect(detail().text()).toContain('2 recorded')
    expect(detail().text()).toContain('Camping tote')
    expect(detail().text()).toContain('Garage shelf')
    expect(detail().text()).toContain('No item photo available')
    expect(detail().findAll('button').some(button => button.text() === 'Consume')).toBe(false)
    await detail().findAll('button').find(button => button.text() === 'Edit item details')!.trigger('click')
    await wrapper.get('#reference-name').setValue('New lantern name')
    await wrapper.get('.local-reference-manager form').trigger('submit')
    await flushPromises()
    expect(detail().text()).toContain('New lantern name')
    expect(detail().text()).toContain('2 recorded')
    await detail().get('.item-stock-row button[aria-haspopup="menu"]').trigger('click')
    await detail().findAll('[role="menuitem"]').find(button => button.text() === 'Move')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('#movement-quantity').exists()).toBe(true)
    await detail().findAll('button').find(button => button.text() === 'Cancel')!.trigger('click')
    expect(detail().text()).toContain('Camping tote')
    wrapper.unmount()
  })

  it('uploads a selected file and clears the custom photograph explicitly', async () => {
    const decode = mockPhotoBrowser()
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Locations')!.trigger('click')
    await flushPromises()
    await wrapper.findAll('.local-location-tree button').find(button => button.text() === 'Details')!.trigger('click')
    await flushPromises()
    const panel = () => wrapper.get('[aria-label="Room image"]')
    const openPicker = async () => {
      await panel().findAll('button').find(button => button.text() === 'Choose room image')!.trigger('click')
      await flushPromises()
    }
    await openPicker()
    const file = new File(['fixture'], 'room.jpg', { type: 'image/jpeg' })
    Object.defineProperty(file, 'arrayBuffer', { value: async () => new Uint8Array([255, 216, 255, 217]).buffer })
    expect(panel().get('#location-photo-capture').attributes('capture')).toBe('environment')
    const input = panel().get('#location-photo-upload')
    Object.defineProperty(input.element, 'files', { configurable: true, value: [file] })
    await input.trigger('change')
    decode.mockRejectedValueOnce(new Error('decode failed'))
    const writes = () => f.fetcher.mock.calls.filter(([request]) => (request as Request).method === 'PATCH')
    await panel().findAll('button').find(button => button.text() === 'Upload photo')!.trigger('click')
    await flushPromises()
    expect(panel().text()).toContain('Could not prepare photo')
    expect(writes()).toHaveLength(0)
    // A local preparation failure is not an uncertain server write.
    await panel().findAll('button').find(button => button.text() === 'Upload photo')!.trigger('click')
    await flushPromises()
    expect(panel().get('img.room-gallery-hero').attributes('alt')).toBe('Custom location photograph')
    await openPicker()
    await panel().findAll('button').find(button => button.text() === 'No image')!.trigger('click')
    await panel().findAll('button').find(button => button.text() === 'Save image')!.trigger('click')
    await flushPromises()
    expect(panel().text()).toContain('No room image selected.')
    wrapper.unmount()
  })

  it('chooses and clears a bundled room photograph and restores the choice after reopening', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    const openRoom = async () => {
      await wrapper.findAll('.nav-link').find(button => button.text() === 'Locations')!.trigger('click')
      await flushPromises()
      await wrapper.findAll('.local-location-tree button').find(button => button.text() === 'Details')!.trigger('click')
      await flushPromises()
    }
    await openRoom()
    const panel = () => wrapper.get('[aria-label="Room image"]')
    const openPicker = async () => {
      await panel().findAll('button').find(button => button.text() === 'Choose room image')!.trigger('click')
      await flushPromises()
    }
    await openPicker()
    expect(panel().findAll('.shared-media-grid img')).toHaveLength(16)
    await panel().findAll('.shared-media-grid button').find(button => button.text().includes('Garage'))!.trigger('click')
    const search = panel().get('input[type="search"]')
    await search.setValue('Kitchen')
    await panel().get('.shared-media-search').trigger('submit')
    await flushPromises()
    expect(panel().findAll('.shared-media-grid button')[0]!.text()).toContain('Kitchen')
    expect(panel().findAll('button').find(button => button.text() === 'Save image')!.attributes('disabled')).toBeDefined()
    expect(panel().text()).toContain('Best title matches')
    await panel().findAll('.shared-media-grid button').find(button => button.text().includes('Kitchen'))!.trigger('click')
    await panel().findAll('button').find(button => button.text() === 'Save image')!.trigger('click')
    await flushPromises()
    expect(panel().get('img.room-gallery-hero').attributes('alt')).toBe('Representative Kitchen')
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Find')!.trigger('click')
    await flushPromises()
    await openRoom()
    expect(panel().get('img.room-gallery-hero').attributes('alt')).toBe('Representative Kitchen')
    await openPicker()
    await panel().findAll('button').find(button => button.text() === 'No image')!.trigger('click')
    await panel().findAll('button').find(button => button.text() === 'Save image')!.trigger('click')
    await flushPromises()
    expect(panel().text()).toContain('No room image selected.')
    expect(panel().find('img.room-gallery-hero').exists()).toBe(false)
    wrapper.unmount()
  })

  it('creates a new item from quick capture, retries the same creation, then adds it with its own key and links the photo', async () => {
    mockPhotoBrowser()
    const f = fixture()
    f.signIn()
    f.loseCatalogueCreate()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === 'Add items to box')!.trigger('click')
    await flushPromises()
    const panel = () => wrapper.get('[aria-label="Quick packing"]')
    await panel().findAll('button').find(button => button.text() === 'Add item')!.trigger('click')
    await flushPromises()
    const sheet = () => panel().get('[aria-label="Quick capture"]')
    const file = new File([new Uint8Array(2 * 1024 * 1024)], 'pegs.jpg', { type: 'image/jpeg' })
    Object.defineProperty(file, 'arrayBuffer', { value: async () => new Uint8Array([255, 216, 255, 217]).buffer })
    const input = sheet().get('#capture-camera')
    expect(input.attributes('capture')).toBe('environment')
    Object.defineProperty(input.element, 'files', { configurable: true, value: [file] })
    await input.trigger('change')
    await flushPromises()
    expect(sheet().get('.comb-capture-thumb').attributes('src')).toBe('data:image/jpeg;base64,/9j/2Q==')
    await sheet().get('#capture-what').setValue('Tent pegs')
    await sheet().get('#capture-what').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    const requests = () => f.fetcher.mock.calls.map(([request]) => request as Request)
    const creates = () => requests().filter(request => request.method === 'POST' && new URL(request.url).pathname === base + '/catalogue-items')
    const stockWrites = () => requests().filter(request => request.method === 'POST' && new URL(request.url).pathname.endsWith('/placements'))
    const uploads = () => requests().filter(request => request.method === 'PATCH' && new URL(request.url).pathname.includes('/media-links/'))
    expect(sheet().findAll('[role="option"]').some(option => option.text().includes('add another'))).toBe(false)
    await sheet().findAll('[role="option"]').find(option => option.text().includes('+ New item: Tent pegs'))!.trigger('click')
    await sheet().get('#capture-quantity').setValue('4')
    await sheet().get('.comb-capture-form').trigger('submit')
    await flushPromises()
    expect(sheet().text()).toContain('outcome could not be confirmed')
    expect(sheet().get('fieldset').attributes('disabled')).toBeDefined()
    expect(panel().get('[aria-label="Close dialog"]').attributes('disabled')).toBeDefined()
    expect(stockWrites()).toHaveLength(0)
    expect(uploads()).toHaveLength(0)
    await sheet().findAll('button').find(button => button.text() === 'Retry same request')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Tent pegs ×4 → Box 42')
    expect(panel().find('[aria-label="Quick capture"]').exists()).toBe(false)
    const created = (await f.api.forSession(session).catalogue({ q: 'Tent pegs' })).data.find(row => row.name === 'Tent pegs')!
    expect(created.id).not.toBe(item.id)
    expect(creates()).toHaveLength(2)
    expect(creates()[0].headers.get('Idempotency-Key')).toBeTruthy()
    expect(creates()[1].headers.get('Idempotency-Key')).toBe(creates()[0].headers.get('Idempotency-Key'))
    const createBody = await creates()[0].json()
    expect(await creates()[1].json()).toEqual(createBody)
    expect(createBody).toEqual({ name: 'Tent pegs', upc: null, category: null })
    expect(stockWrites()).toHaveLength(1)
    expect(stockWrites()[0].headers.get('Idempotency-Key')).not.toBe(creates()[0].headers.get('Idempotency-Key'))
    expect(await stockWrites()[0].json()).toEqual({ itemId: created.id, quantity: 4, notes: null, packingSessionId: '018f0000-0000-7000-8000-000000000099' })
    expect(uploads()).toHaveLength(1)
    expect(new URL(uploads()[0].url).pathname).toBe(base + '/media-links/item/' + created.id)
    expect(await uploads()[0].json()).toMatchObject({ action: 'upload', title: 'Tent pegs', visibility: 'household', image: '/9j/2Q==' })
    expect(panel().get('.comb-pack-row-new').text()).toContain('Tent pegs')
    wrapper.unmount()
  })

  it('keeps the same box active after acquisition and transfer, retries exactly once and finishes explicitly', async () => {
    const f = fixture()
    f.signIn()
    f.addLooseStock()
    f.losePack()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === 'Add items to box')!.trigger('click')
    await flushPromises()
    const panel = () => wrapper.get('[aria-label="Quick packing"]')
    expect(panel().get('.comb-pack-box .box-number-large').text()).toBe('42')
    const sheet = () => panel().get('[aria-label="Quick capture"]')
    const capture = async (term: string) => {
      await panel().findAll('button').find(button => button.text() === 'Add item')!.trigger('click')
      await flushPromises()
      await sheet().findAll('button').find(button => button.text() === 'Skip photo')!.trigger('click')
      await sheet().get('#capture-what').setValue(term)
      await sheet().get('#capture-what').trigger('keydown', { key: 'Enter' })
      await flushPromises()
    }
    await capture('Lantern')
    expect(panel().find('select#capture-what').exists()).toBe(false)
    await sheet().findAll('[role="option"]').find(option => option.text().includes('Lantern · add another'))!.trigger('click')
    await sheet().get('[aria-label="Increase quantity"]').trigger('click')
    await sheet().get('.comb-capture-form').trigger('submit')
    await flushPromises()
    expect(sheet().text()).toContain('outcome could not be confirmed')
    expect(sheet().get('fieldset').attributes('disabled')).toBeDefined()
    await sheet().findAll('button').find(button => button.text() === 'Retry same request')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Lantern ×2 → Box 42')
    expect(panel().find('[aria-label="Quick capture"]').exists()).toBe(false)
    await capture('Lantern')
    const loose = sheet().findAll('[role="option"]').find(option => option.text().includes('Lantern ×5') && option.text().includes('Garage shelf'))!
    expect(loose.text()).toContain('Moves it from there')
    await loose.trigger('click')
    expect(sheet().text()).toContain('Up to 5 from there')
    await sheet().get('#capture-quantity').setValue('3')
    await sheet().get('.comb-capture-form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Lantern ×3 → Box 42')
    const history = panel().get('[aria-label="Packing additions"]')
    expect(history.findAll('li')).toHaveLength(2)
    expect(history.text()).toContain('Lantern ×3')
    expect(history.text()).toContain('Lantern ×2')
    const writes = f.fetcher.mock.calls.map(([request]) => request as Request).filter(request =>
      request.method === 'POST' && (/\/placements$|\/transfer$/.test(new URL(request.url).pathname)))
    expect(writes).toHaveLength(3)
    expect(writes[0].headers.get('Idempotency-Key')).toBeTruthy()
    expect(writes[1].headers.get('Idempotency-Key')).toBe(writes[0].headers.get('Idempotency-Key'))
    expect(await writes[1].json()).toEqual(await writes[0].json())
    expect(writes[2].headers.get('If-Match')).toBe('"3"')
    expect(await writes[2].json()).toEqual({ containerId: box.id, quantity: 3, packingSessionId: '018f0000-0000-7000-8000-000000000099' })
    wrapper.unmount()
    window.history.replaceState(null, '', '#/home')
    const reopened = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await reopened.get('[aria-label="Packing, 1 box open"]').trigger('click')
    await flushPromises()
    expect(reopened.get('[aria-label="Packing additions"]').findAll('li')).toHaveLength(2)
    expect(reopened.get('[aria-label="Packing additions"]').text()).toContain('Lantern ×3')
    f.loseUndo()
    const additions = () => reopened.get('[aria-label="Packing additions"]')
    await additions().get('[aria-label="Undo Lantern ×2"]').trigger('click')
    expect(reopened.text()).toContain('Undo Lantern ×2?')
    await reopened.findAll('button').find(button => button.text() === 'Keep action')!.trigger('click')
    expect(additions().find('[aria-label="Undo Lantern ×2"]').exists()).toBe(true)
    await additions().get('[aria-label="Undo Lantern ×2"]').trigger('click')
    await reopened.findAll('button').find(button => button.text() === 'Confirm undo')!.trigger('click')
    await flushPromises()
    expect(reopened.text()).toContain('outcome could not be confirmed')
    await reopened.findAll('button').find(button => button.text() === 'Retry')!.trigger('click')
    await flushPromises()
    expect(reopened.text()).toContain('Undid Lantern ×2.')
    expect(additions().text()).toContain('Undone')
    expect(additions().find('[aria-label="Undo Lantern ×2"]').exists()).toBe(false)
    const undos = f.fetcher.mock.calls.map(([request]) => request as Request).filter(request =>
      request.method === 'POST' && new URL(request.url).pathname.endsWith('/undo'))
    expect(undos).toHaveLength(2)
    expect(undos[0].headers.get('Idempotency-Key')).toBeTruthy()
    expect(undos[1].headers.get('Idempotency-Key')).toBe(undos[0].headers.get('Idempotency-Key'))
    expect(await undos[1].json()).toEqual(await undos[0].json())
    await reopened.findAll('button').find(button => button.text() === 'Done with this box')!.trigger('click')
    await flushPromises()
    const summary = reopened.get('dialog[open]')
    expect(summary.text()).toContain('Box 42')
    expect(summary.findAll('dt').map(node => node.text())).toEqual(['kinds', 'packed', 'new today'])
    expect(summary.findAll('dd').map(node => node.text())).toEqual(['1', '1', '0'])
    await summary.get('[aria-label="Close dialog"]').trigger('click')
    await flushPromises()
    expect(reopened.find('[aria-label="Quick packing"]').exists()).toBe(false)
    expect(window.location.hash).toBe('#/pack')
    reopened.unmount()
  })

  it.each(['Print label', 'Place it', 'Pack another box', 'Back to Home'])('routes Done with this box → %s', async action => {
    const f = fixture()
    f.signIn()
    f.showContents()
    const parent = '#/groups/' + session.groupId + '/boxes/' + box.id
    window.history.replaceState(null, '', parent)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      await wrapper.findAll('button').find(button => button.text() === 'Add items to box')!.trigger('click')
      await flushPromises()
      await wrapper.get('[aria-label="Quick packing"]').findAll('button').find(button => button.text() === 'Done with this box')!.trigger('click')
      await flushPromises()
      const summary = wrapper.get('dialog[open]')
      expect(summary.text()).toContain('Box 42')
      expect(summary.findAll('dd').map(node => node.text())).toEqual(['1', '0', '0'])
      await summary.findAll('button').find(button => button.text() === action)!.trigger('click')
      await flushPromises()
      if (action === 'Print label') expect(window.location.hash).toBe(parent + '/print-label')
      else if (action === 'Back to Home') {
        expect(window.location.hash).toBe('#/home')
        expect(wrapper.get('h1').text()).toBe('Home')
        expect(wrapper.find('[aria-label="Quick packing"]').exists()).toBe(false)
      }
      else if (action === 'Place it') {
        expect(window.location.hash).toBe('#/groups/' + session.groupId + '/locations/place-box-first')
        const placement = wrapper.get('[aria-label="Move box by scan"]')
        expect(placement.text()).toContain('Box 42')
        expect(placement.text()).toContain('Select a place')
      } else {
        expect(window.location.hash).toBe('#/pack')
        expect(wrapper.get('[aria-label="Inventory boxes"]').text()).toContain('Choose another box')
        expect(wrapper.find('.box-card').exists()).toBe(false)
        await wrapper.findAll('button').find(button => button.text() === '+ Add a box')!.trigger('click')
        await flushPromises()
        await wrapper.get('#box-label').setValue('Next box')
        await wrapper.get('.local-container-form form').trigger('submit')
        await flushPromises()
        expect(wrapper.get('[aria-label="Quick packing"] .comb-pack-box .box-number-large').text()).toBe('43')
      }
    } finally { wrapper.unmount() }
  })

  it('reopens the last packed box into a fresh session and restores its packing screen', async () => {
    const f = fixture()
    f.signIn()
    f.showContents()
    window.history.replaceState(null, '', '#/groups/' + session.groupId + '/boxes/' + box.id)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      await wrapper.findAll('button').find(button => button.text() === 'Add items to box')!.trigger('click')
      await flushPromises()
      await wrapper.get('[aria-label="Quick packing"]').findAll('button').find(button => button.text() === 'Done with this box')!.trigger('click')
      await flushPromises()
      expect(wrapper.get('dialog[open] h2').text()).toBe('Box 42 is packed!')
      expect(wrapper.find('[role="tabpanel"]').exists()).toBe(false)
      await wrapper.get('dialog[open]').findAll('button').find(button => button.text() === 'Reopen')!.trigger('click')
      await flushPromises()
      expect(wrapper.find('dialog[open]').exists()).toBe(false)
      expect(wrapper.get('[role="tab"][aria-selected="true"]').attributes('aria-label')).toContain('Box 42')
      expect(wrapper.get('[role="tabpanel"]').get('.comb-pack-add').attributes('disabled')).toBeUndefined()
      expect(wrapper.get('.comb-packing-pill').attributes('aria-label')).toBe('Packing, 1 box open')
      const posts = f.fetcher.mock.calls.map(([request]) => request as Request).filter(request => request.method === 'POST' && new URL(request.url).pathname.includes('/packing-session/'))
      expect(posts.map(request => new URL(request.url).pathname.split('/packing-session')[1])).toEqual(['/boxes', '/boxes/' + box.id + '/close', '/boxes/' + box.id + '/reopen', '/boxes'])
      expect(await posts[2]!.json()).toEqual({ expectedSessionId: null })
      expect(await posts[3]!.json()).toEqual({ expectedSessionId: null, containerId: box.id })
    } finally { wrapper.unmount() }
  })

  it('resumes explicit packing after reopening the app and finishes without changing stock', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('Packing in progress')
    await wrapper.findAll('button').find(button => button.text() === 'Add items to box')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('[aria-label="Quick packing"]').exists()).toBe(true)
    await wrapper.findAll('button').find(button => button.text() === 'Pause')!.trigger('click')
    wrapper.unmount()
    // Open the home URL explicitly; refresh of a detail now stays there.
    window.history.replaceState(null, '', '#/home')
    const second = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(second.get('[aria-label="Home"]').text()).not.toContain('Resume packing')
    await second.get('[aria-label="Packing, 1 box open"]').trigger('click')
    await flushPromises()
    expect(second.find('[aria-label="Quick packing"]').exists()).toBe(true)
    await second.findAll('button').find(button => button.text() === 'Finish packing')!.trigger('click')
    await flushPromises()
    expect(second.get('dialog[open] input[type="checkbox"]').element).toHaveProperty('checked', true)
    await second.findAll('button').find(button => button.text() === 'Finish session')!.trigger('click')
    await flushPromises()
    await second.findAll('.nav-link').find(button => button.text() === 'Home')!.trigger('click')
    await flushPromises()
    expect(second.find('.comb-packing-pill').exists()).toBe(false)
    expect(f.fetcher.mock.calls.map(([request]) => request as Request).filter(request => request.method === 'POST' && new URL(request.url).pathname.endsWith('/placements'))).toHaveLength(0)
    second.unmount()
  })

  it('redirects old item-scoped stock links and changes filters in place with browser history', async () => {
    const f = fixture()
    f.signIn()
    const parent = '#/groups/' + session.groupId + '/items/' + item.id
    const legacy = '#/groups/' + session.groupId + '/stock-view/all?itemId=' + item.id + '&purpose=household&expiresBy=2027-06-01'
    window.history.replaceState(null, '', legacy)
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    expect(window.location.hash).toBe(parent + '?purpose=household&expiresBy=2027-06-01')
    const detail = wrapper.get('[aria-label="Item information"]')
    expect(detail.text()).toContain('2 of 2 items in 1 place')
    expect(detail.text()).toContain('Current stock only')
    expect(detail.get('.item-use-pill').text()).toBe('Household')
    const original = detail.element
    await detail.get('[aria-label="Remove filter: Expires by 2027-06-01"]').trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent + '?purpose=household')
    expect(wrapper.get('[aria-label="Item information"]').element).toBe(original)
    expect(f.fetcher.mock.calls.filter(([r]) => {
      const url = new URL((r as Request).url)
      return url.pathname === base + '/stock' && url.searchParams.get('itemId') === item.id && !url.searchParams.has('purpose')
    })).toHaveLength(0)
    window.history.replaceState(null, '', parent + '?purpose=sale')
    window.dispatchEvent(new PopStateEvent('popstate'))
    await flushPromises()
    expect(wrapper.get('[aria-label="Item information"]').element).toBe(original)
    expect(detail.text()).toContain('0 of 2 items in 0 places')
    expect(detail.text()).toContain('No stock matches')
    await detail.findAll('button').find(b => b.text() === 'Clear filters')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent)
    expect(detail.find('.item-stock-row').exists()).toBe(true)
    expect(detail.text()).not.toContain('Current stock only')
    expect(detail.get('.item-use-pill').text()).toBe('Household')
    expect(f.fetcher.mock.calls.filter(([r]) => new URL((r as Request).url).pathname.endsWith('/stock-details'))).toHaveLength(0)
    wrapper.unmount()
  })

  it('opens implemented stock workspaces, filters expiry and returns from an exact stock record', async () => {
    const f = fixture()
    f.individualPlacement()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.get('[aria-label="Workspaces"] button[aria-label="Pantry"]').trigger('click')
    await flushPromises()
    const view = () => wrapper.get('[aria-label="Pantry"]')
    expect(view().text()).toContain('TEST-BATCH')
    expect(view().text()).toContain('1 Jun 2027')
    const route = '#/groups/' + session.groupId + '/stock-view/pantry'
    expect(window.location.hash).toBe(route)
    await view().findAll('button').find(button => button.text() === 'Expiring by date')!.trigger('click')
    await view().get('#stock-view-cutoff').setValue('2027-06-01')
    await view().get('form').trigger('submit')
    await flushPromises()
    expect(window.location.hash).toBe(route + '?expiresBy=2027-06-01')
    await view().findAll('button').find(button => button.text() === 'View stock record')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe('#/groups/' + session.groupId + '/items/' + item.id + '/stock/' + placement.id)
    await wrapper.findAll('button').find(button => button.text().includes('Back to stock list'))!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(route + '?expiresBy=2027-06-01')
    await view().findAll('button').find(button => button.text() === 'Make & Sell')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="Make & Sell"]').text()).toContain('No positive stock matches')
    wrapper.unmount()
  })

  it('saves individual workspace visibility and restores it in a new app', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(wrapper.get('[aria-label="Workspaces"]').text()).toContain('Pantry')
    expect(wrapper.get('[aria-label="Workspaces"]').text()).toContain('Make & Sell')
    expect(wrapper.get('[aria-label="Workspaces"]').text()).toContain('Manage things you make and sell')
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Settings')!.trigger('click')
    await flushPromises()
    await wrapper.get('[data-tab=workspaces]').trigger('click')
    await flushPromises()
    const settings = wrapper.get('[aria-label="Settings"]')
    const pantry = settings.findAll('label').find(row => row.text().includes('Pantry'))!
    await pantry.get('input').setValue(false)
    await settings.get('form').trigger('submit')
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Home')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="Workspaces"]').text()).not.toContain('Pantry')
    expect(wrapper.get('[aria-label="Workspaces"]').text()).toContain('Make & Sell')
    wrapper.unmount()
    const second = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(second.get('[aria-label="Workspaces"]').text()).not.toContain('Pantry')
    expect(second.get('[aria-label="Workspaces"]').text()).not.toContain('Crafts')
    await second.findAll('.nav-link').find(button => button.text() === 'Settings')!.trigger('click')
    await flushPromises()
    await second.get('[data-tab=workspaces]').trigger('click')
    await flushPromises()
    const restoredPantry = second.get('[aria-label="Settings"]').findAll('label').find(row => row.text().includes('Pantry'))!
    expect((restoredPantry.get('input').element as HTMLInputElement).checked).toBe(false)
    second.unmount()
  })

  it('manages shareable warranty policy settings with safe create retry and stale edit review', async () => {
    const f = fixture()
    f.signIn()
    f.losePolicyCreate()
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Settings')!.trigger('click')
    await wrapper.get('[data-tab=household]').trigger('click')
    await flushPromises()
    await wrapper.get('[aria-label="Purchases & warranties"] button').trigger('click')
    await flushPromises()
    const parent = '#/groups/' + session.groupId + '/settings/warranty-policies'
    expect(window.location.hash).toBe(parent)
    const section = () => wrapper.get('[aria-label="Warranty policies"]')
    expect(section().text()).toContain('No warranty policies')
    await section().get('button.local-primary').trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent + '/new')
    const form = () => wrapper.get('form[aria-label="Warranty policy details"]')
    await form().get('#policy-name').setValue('Example card')
    await form().get('[aria-label="Maximum warranty duration"]').findAll('button').find(button => button.text() === 'Additional duration')!.trigger('click')
    await form().trigger('submit')
    await flushPromises()
    expect(form().text()).toContain('Retry same creation')
    expect(form().get('fieldset').attributes('disabled')).toBeDefined()
    await form().trigger('submit')
    await flushPromises()
    const id = '018f0000-0000-7000-8000-000000000995'
    expect(window.location.hash).toBe(parent + '/' + id)
    expect(section().text()).toContain('Example card')
    const posts = f.fetcher.mock.calls.map(([request]) => request as Request).filter(request => request.method === 'POST' && new URL(request.url).pathname.endsWith('/warranty-policies'))
    expect(posts).toHaveLength(2)
    expect(posts[0].headers.get('Idempotency-Key')).toBe(posts[1].headers.get('Idempotency-Key'))
    expect(await posts[0].clone().json()).toEqual(await posts[1].clone().json())
    await section().findAll('button').find(button => button.text() === 'Edit policy')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent + '/' + id + '/edit')
    await form().get('[aria-label="Extension"]').findAll('button').find(button => button.text() === 'Fixed duration')!.trigger('click')
    await form().get('#policy-fixed-duration').setValue('6')
    await form().get('[aria-label="Duration unit"]').findAll('button').find(button => button.text() === 'Months')!.trigger('click')
    await form().trigger('submit')
    await flushPromises()
    expect(section().text()).toContain('Add 6 months')
    await section().findAll('button').find(button => button.text() === 'Edit policy')!.trigger('click')
    await flushPromises()
    f.stalePolicyEdit()
    await form().get('#policy-name').setValue('Stale draft')
    await form().trigger('submit')
    await flushPromises()
    expect(section().text()).toContain('Review the current policy')
    await section().findAll('button').find(button => button.text() === 'Review current policies')!.trigger('click')
    await flushPromises()
    expect(section().text()).toContain('Changed elsewhere')
    wrapper.unmount()
    const count = f.fetcher.mock.calls.length
    const reload = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(reload.get('[aria-label="Warranty policies"]').text()).toContain('Changed elsewhere')
    expect(f.fetcher.mock.calls.slice(count).every(([request]) => (request as Request).method === 'GET')).toBe(true)
    reload.unmount()
  })

  it('records exact purchase facts directly for a single unit', async () => {
    const f = fixture()
    f.individualPlacement()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Items')!.trigger('click')
    await flushPromises()
    await wrapper.get('.item-name-link').trigger('click')
    await flushPromises()
    const detail = () => wrapper.get('[aria-label="Item information"]')
    const open = async (name: string) => {
      await detail().get('.item-stock-row button[aria-haspopup="menu"]').trigger('click')
      await detail().findAll('[role="menuitem"]').find(button => button.text() === name)!.trigger('click')
      await flushPromises()
    }
    const parent = '#/groups/' + session.groupId + '/items/' + item.id
    const stock = parent + '/stock/' + placement.id
    await open('Purchase & warranty')
    expect(window.location.hash).toBe(stock + '/purchase')
    expect(detail().text()).toContain('Saved for this one item.')
    const form = () => detail().get('form[aria-label="Purchase and warranty"]')
    const warranty = () => detail().get('[role="tabpanel"][id$="-warranty-panel"]')
    const changeTab = async (name: string) => {
      await detail().findAll('[role="tab"]').find(button => button.text() === name)!.trigger('click')
      await flushPromises()
    }
    await form().get('#purchase-amount').setValue('12345678.90')
    await form().get('#purchase-currency').setValue('CAD')
    await form().get('#purchase-date').setValue('2024-02-29')
    await changeTab('Warranty')
    expect(window.location.hash).toBe(stock + '/purchase')
    expect(detail().findAll('dialog')).toHaveLength(1)
    expect((form().get('#purchase-amount').element as HTMLInputElement).value).toBe('12345678.90')
    const estimate = () => warranty().get('[aria-label="Manufacturer warranty estimate"]')
    expect(estimate().text()).toContain('Add a purchase date and warranty length')
    await warranty().get('#warranty-duration').setValue('24')
    await warranty().get('#warranty-unit').setValue('months')
    expect(estimate().text()).toContain('Save to see when coverage ends.')
    await form().trigger('submit')
    await flushPromises()
    expect(estimate().get('time').attributes('datetime')).toBe('2026-02-28')
    await warranty().get('button[aria-label="About the coverage estimate"]').trigger('click')
    expect(warranty().text()).toContain('not verified coverage')
    await warranty().get('#warranty-duration').setValue('36')
    expect(estimate().find('time').exists()).toBe(false)
    expect(estimate().text()).toContain('Save to see when coverage ends.')
    const requests = f.fetcher.mock.calls.map(([request]) => request as Request).filter(request => request.method === 'PATCH' && new URL(request.url).pathname.endsWith('/purchase'))
    expect(requests).toHaveLength(1)
    expect(requests.map(request => request.headers.get('If-Match'))).toEqual(['"1"'])
    expect(await requests[0].clone().json()).toMatchObject({ amount: '12345678.90', currency: 'CAD', warrantyDuration: 24, warrantyUnit: 'months' })
    await detail().findAll('button').find(button => button.text() === 'Done')!.trigger('click')
    await flushPromises()
    await detail().findAll('button').find(button => button.text() === 'Discard')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent)
    wrapper.unmount()
  })

  it('preserves existing frozen policy terms and exact historical prices until an explicit replacement', async () => {
    const f = fixture()
    f.individualPlacement()
    f.existingWarrantySnapshot()
    f.signIn()
    const stock = '#/groups/' + session.groupId + '/items/' + item.id + '/stock/' + placement.id
    window.history.replaceState(null, '', stock + '/purchase')
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    const form = () => wrapper.get('form[aria-label="Purchase and warranty"]')
    const ext = () => wrapper.get('[aria-label="Extended warranty"]')
    const writes = () => f.fetcher.mock.calls.map(([request]) => request as Request).filter(request =>
      request.method === 'PATCH' && new URL(request.url).pathname.endsWith('/warranty-policy'))
    expect((form().get('#purchase-amount').element as HTMLInputElement).value).toBe('12345678.9012')
    await form().get('#purchase-store').setValue('Hardware store')
    await form().trigger('submit')
    await flushPromises()
    await wrapper.findAll('[role="tab"]').find(button => button.text() === 'Warranty')!.trigger('click')
    expect(ext().text()).toContain('Example card')
    expect(ext().text()).toContain('Saved version 1')
    expect(ext().text()).toContain('Current policy version: 2')
    expect(ext().get('time').attributes('datetime')).toBe('2027-02-28')
    expect(ext().find('input[role="combobox"]').exists()).toBe(true)
    expect(writes()).toHaveLength(0)
    const purchaseWrites = f.fetcher.mock.calls.map(([request]) => request as Request).filter(request =>
      request.method === 'PATCH' && new URL(request.url).pathname.endsWith('/purchase'))
    expect(purchaseWrites).toHaveLength(1)
    expect(await purchaseWrites[0]!.clone().json()).toMatchObject({ amount: '12345678.9012', currency: 'CAD', store: 'Hardware store', warrantyDuration: 24, warrantyUnit: 'months' })
    await wrapper.findAll('button').find(button => button.text() === 'Done')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="Details for this unit"]').text()).toContain('28 Feb 2027')
    await wrapper.get('[aria-label="Stock actions"]').findAll('button').find(button => button.text() === 'Purchase & warranty')!.trigger('click')
    await flushPromises()
    await wrapper.findAll('[role="tab"]').find(button => button.text() === 'Warranty')!.trigger('click')
    await flushPromises()
    expect(ext().text()).toContain('Saved version 1')
    expect(ext().text()).toContain('Current policy version: 2')
    await ext().get('input[role="combobox"]').setValue('Revised card')
    await ext().get('input[role="combobox"]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    await ext().get('[role="option"]').trigger('click')
    expect(ext().text()).toContain('Selected: Revised card')
    expect(ext().text()).toContain('Saving replaces the historical policy terms')
    expect(writes()).toHaveLength(0)
    await form().trigger('submit')
    await flushPromises()
    expect(writes()).toHaveLength(1)
    expect(writes()[0]!.headers.get('If-Match')).toBe('"3"')
    expect(await writes()[0]!.clone().json()).toEqual({ policy: { policyId: '018f0000-0000-7000-8000-000000000995', policyVersion: 2 } })
    expect(ext().text()).toContain('Revised card')
    expect(ext().text()).toContain('Saved version 2')
    expect(ext().text()).not.toContain('Recorded terms unchanged.')
    wrapper.unmount()
  })

  it('creates and explicitly attaches a household policy, then clears it without changing purchase facts', async () => {
    const f = fixture()
    f.individualPlacement()
    f.signIn()
    const stock = '#/groups/' + session.groupId + '/items/' + item.id + '/stock/' + placement.id
    window.history.replaceState(null, '', stock + '/purchase')
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    const form = () => wrapper.get('form[aria-label="Purchase and warranty"]')
    const warranty = () => wrapper.get('[role="tabpanel"][id$="-warranty-panel"]')
    const ext = () => wrapper.get('[aria-label="Extended warranty"]')
    const tab = async (name: string) => {
      await wrapper.findAll('[role="tab"]').find(button => button.text() === name)!.trigger('click')
      await flushPromises()
    }
    const requests = () => f.fetcher.mock.calls.map(([request]) => request as Request)
    const writes = () => requests().filter(request => request.method === 'PATCH' && new URL(request.url).pathname.endsWith('/warranty-policy'))
    await tab('Warranty')
    expect(ext().text()).toContain('None')
    expect(ext().find('input[role="combobox"]').exists()).toBe(true)
    await tab('Purchase')
    await form().get('#purchase-date').setValue('2024-02-29')
    await tab('Warranty')
    await warranty().get('#warranty-duration').setValue('24')
    await warranty().get('#warranty-unit').setValue('months')
    const input = ext().get('input[role="combobox"]')
    await input.setValue('Example card')
    await input.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    await ext().get('button[aria-label="Create policy"]').trigger('click')
    await flushPromises()
    const policyForm = wrapper.get('form[aria-label="Warranty policy details"]')
    expect((policyForm.get('#policy-name').element as HTMLInputElement).value).toBe('Example card')
    await policyForm.get('[aria-label="Maximum warranty duration"]').findAll('button').find(button => button.text() === 'Additional duration')!.trigger('click')
    await policyForm.trigger('submit')
    await flushPromises()
    const creates = requests().filter(request => request.method === 'POST' && new URL(request.url).pathname.endsWith('/warranty-policies'))
    expect(creates).toHaveLength(1)
    expect(creates[0]!.headers.get('Idempotency-Key')).toBeTruthy()
    expect(writes()).toHaveLength(0)
    expect(ext().text()).toContain('Selected: Example card')
    expect(warranty().get('fieldset').attributes('disabled')).toBeUndefined()
    expect(document.activeElement).toBe(form().get('button[type="submit"]').element)
    await tab('Purchase')
    expect(wrapper.get('[role="tab"][aria-selected="true"]').text()).toBe('Purchase')
    expect(ext().text()).toContain('Selected: Example card')
    expect(requests().filter(request => request.method === 'PATCH' && new URL(request.url).pathname.endsWith('/purchase'))).toHaveLength(0)
    await form().trigger('submit')
    await flushPromises()
    expect(writes()).toHaveLength(1)
    expect(writes()[0]!.headers.get('If-Match')).toBe('"2"')
    expect(await writes()[0]!.clone().json()).toEqual({ policy: { policyId: '018f0000-0000-7000-8000-000000000995', policyVersion: 1 } })
    await tab('Warranty')
    expect(ext().get('time').attributes('datetime')).toBe('2027-02-28')
    await ext().get('button[aria-label="Clear policy"]').trigger('click')
    expect(writes()).toHaveLength(1)
    await ext().get('button[aria-label="Cancel policy change"]').trigger('click')
    await flushPromises()
    expect(ext().get('time').attributes('datetime')).toBe('2027-02-28')
    await ext().get('button[aria-label="Clear policy"]').trigger('click')
    await form().trigger('submit')
    await flushPromises()
    expect(writes()).toHaveLength(2)
    expect(writes()[1]!.headers.get('If-Match')).toBe('"3"')
    expect(await writes()[1]!.clone().json()).toEqual({ policy: null })
    expect(ext().text()).toContain('None')
    expect(ext().find('time').exists()).toBe(false)
    expect(warranty().get('time').attributes('datetime')).toBe('2026-02-28')
    expect(requests().filter(request => request.method === 'PATCH' && new URL(request.url).pathname.endsWith('/purchase'))).toHaveLength(1)
    await tab('Purchase')
    expect((form().get('#purchase-date').element as HTMLInputElement).value).toBe('2024-02-29')
    wrapper.unmount()
  })

  it('explicitly tracks a selected individual unit and keeps its recorded quantity', async () => {
    const f = fixture()
    f.individualPlacement()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Items')!.trigger('click')
    await flushPromises()
    await wrapper.get('.item-name-link').trigger('click')
    await flushPromises()
    const detail = () => wrapper.get('[aria-label="Item information"]')
    const open = async () => {
      await detail().get('.item-stock-row button[aria-haspopup="menu"]').trigger('click')
      await detail().findAll('[role="menuitem"]').find(button => button.text() === 'Serial & model')!.trigger('click')
      await flushPromises()
    }
    const form = () => detail().get('form[aria-label="Individual asset details"]')
    expect(detail().text()).toContain('1 recorded')
    await open()
    expect(form().text()).toContain('Not individually tracked')
    await form().get('#asset-serial').setValue('SERIAL-1')
    await form().get('#asset-model').setValue('MODEL-1')
    await form().trigger('submit')
    await flushPromises()
    expect(detail().text()).toContain('1 recorded')
    await open()
    expect(form().text()).toContain('Individually tracked')
    expect((form().get('#asset-serial').element as HTMLInputElement).value).toBe('SERIAL-1')
    await form().get('#asset-serial').setValue('')
    await form().trigger('submit')
    await flushPromises()
    const requests = f.fetcher.mock.calls.map(([request]) => request as Request).filter(request => request.method === 'PATCH' && new URL(request.url).pathname.endsWith('/asset'))
    expect(requests.map(request => request.headers.get('If-Match'))).toEqual(['"1"', '"2"'])
    expect(await requests[1].clone().json()).toEqual({ serialNumber: null, modelNumber: 'MODEL-1' })
    expect(detail().text()).toContain('1 recorded')
    wrapper.unmount()
  })

  it('edits shared catalogue text, clears a field, and requires review after a stale edit', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Items')!.trigger('click')
    await flushPromises()
    await wrapper.get('.item-name-link').trigger('click')
    await flushPromises()
    const detail = () => wrapper.get('[aria-label="Item information"]')
    const edit = async () => {
      await detail().findAll('button').find(button => button.text() === 'Edit description & notes')!.trigger('click')
    }
    const form = () => detail().get('form[aria-label="Edit description and notes"]')
    await edit()
    const parent = '#/groups/' + session.groupId + '/items/' + item.id
    expect(window.location.hash).toBe(parent + '/edit-text')
    await form().get('#item-description').setValue('  Camp lantern  ')
    await form().get('#item-notes').setValue('Shared instructions')
    await form().trigger('submit')
    await flushPromises()
    expect(detail().text()).toContain('Camp lantern')
    expect(window.location.hash).toBe(parent)
    expect(detail().text()).toContain('2 recorded')
    await detail().findAll('button').find(button => button.text() === 'Notes & history')!.trigger('click')
    await flushPromises()
    expect(detail().text()).toContain('Shared instructions')
    await edit()
    await form().get('#item-notes').setValue('')
    await form().trigger('submit')
    await flushPromises()
    expect(detail().text()).toContain('No catalogue notes recorded.')
    const writes = () => f.fetcher.mock.calls.map(([request]) => request as Request).filter(request => request.method === 'PATCH' && new URL(request.url).pathname.endsWith('/text'))
    expect(writes()).toHaveLength(2)
    expect(await writes()[0].clone().json()).toEqual({ description: 'Camp lantern', notes: 'Shared instructions' })
    expect(await writes()[1].clone().json()).toEqual({ notes: null })
    expect(writes().map(request => request.headers.get('If-Match'))).toEqual(['"1"', '"2"'])
    f.staleItemText()
    await edit()
    await form().get('#item-notes').setValue('Conflicting notes')
    await form().trigger('submit')
    await flushPromises()
    expect(form().text()).toContain('Review the current item')
    expect(form().get('fieldset').attributes('disabled')).toBeDefined()
    await form().trigger('submit')
    expect(writes()).toHaveLength(3)
    await form().findAll('button').find(button => button.text() === 'Review current item')!.trigger('click')
    await flushPromises()
    expect(detail().text()).toContain('Edited elsewhere')
    wrapper.unmount()
  })

  it('restores item history and details sections from exact links and publishes tab changes', async () => {
    const f = fixture()
    f.signIn()
    const parent = '#/groups/' + session.groupId + '/items/' + item.id
    window.history.replaceState(null, '', parent + '/history')
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    const detail = () => wrapper.get('[aria-label="Item information"]')
    expect(detail().get('[aria-label="Catalogue notes and history"]').isVisible()).toBe(true)
    expect(detail().get('[aria-label="Item activity"]').text()).toContain('Stock moved')
    await detail().findAll('button').find(button => button.text() === 'Details')!.trigger('click')
    expect(window.location.hash).toBe(parent + '/details')
    expect(detail().get('[aria-label="Item definition details"]').isVisible()).toBe(true)
    wrapper.unmount()
    const reload = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    expect(reload.get('[aria-label="Item definition details"]').isVisible()).toBe(true)
    await reload.findAll('button').find(button => button.text() === 'Edit catalogue definition')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent + '/edit')
    await reload.get('dialog[open]').trigger('cancel')
    expect(window.location.hash).toBe(parent + '/details')
    expect(reload.get('[aria-label="Item definition details"]').isVisible()).toBe(true)
    window.history.replaceState(null, '', parent + '/history')
    window.dispatchEvent(new PopStateEvent('popstate'))
    await flushPromises()
    expect(reload.get('[aria-label="Catalogue notes and history"]').isVisible()).toBe(true)
    await reload.findAll('button').find(button => button.text() === 'Stock & places')!.trigger('click')
    expect(window.location.hash).toBe(parent)
    expect(reload.get('[aria-label="Item stock places"]').isVisible()).toBe(true)
    reload.unmount()
  })

  it('loads paginated item history on demand and retries a failed read without fabricated events', async () => {
    const f = fixture()
    f.signIn()
    f.failItemActivity()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Items')!.trigger('click')
    await flushPromises()
    await wrapper.get('.item-name-link').trigger('click')
    await flushPromises()
    const detail = () => wrapper.get('[aria-label="Item information"]')
    const path = base + '/catalogue-items/' + item.id + '/activity'
    expect(f.fetcher.mock.calls.some(([request]) => new URL((request as Request).url).pathname === path)).toBe(false)
    await detail().findAll('button').find(button => button.text() === 'Notes & history')!.trigger('click')
    await flushPromises()
    const timeline = () => detail().get('[aria-label="Item activity"]')
    expect(timeline().text()).toContain('Activity unavailable')
    expect(timeline().find('time').exists()).toBe(false)
    await timeline().findAll('button').find(button => button.text() === 'Retry')!.trigger('click')
    await flushPromises()
    expect(timeline().text()).toContain('Stock addition undone')
    expect(timeline().text()).toContain('Stock moved')
    expect(timeline().get('time').attributes('datetime')).toBe('2026-12-08T12:00:00Z')
    await timeline().get('nav[aria-label="Item activity pages"] button:last-child').trigger('click')
    await flushPromises()
    expect(timeline().text()).toContain('Item created')
    expect(timeline().text()).not.toContain('Stock moved')
    await detail().findAll('button').find(button => button.text() === 'Stock & places')!.trigger('click')
    expect(detail().find('[aria-label="Item activity"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('loads real box activity only when requested and returns to details', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    const path = base + '/containers/' + box.id + '/activity'
    expect(f.fetcher.mock.calls.some(([request]) => new URL((request as Request).url).pathname === path)).toBe(false)
    const parent = '#/groups/' + session.groupId + '/boxes/' + box.id
    await wrapper.findAll('.local-detail-tabs button').find(button => button.text() === 'Activity')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent + '/activity')
    const timeline = wrapper.get('[aria-label="Box activity"]')
    expect(timeline.text()).toContain('Location confirmed')
    expect(timeline.text()).toContain('Box moved')
    expect(timeline.get('time').attributes('datetime')).toBe('2026-12-07T12:00:00Z')
    expect(wrapper.find('.detail-meta').exists()).toBe(false)
    await wrapper.findAll('.local-detail-tabs button')[0].trigger('click')
    expect(wrapper.find('[aria-label="Box activity"]').exists()).toBe(false)
    expect(wrapper.find('.detail-meta').exists()).toBe(true)
    expect(window.location.hash).toBe(parent)
    wrapper.unmount()
    window.history.replaceState(null, '', parent + '/activity')
    const reload = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    expect(reload.get('[aria-label="Box activity"]').isVisible()).toBe(true)
    expect(reload.get('[aria-label="Box activity"]').text()).toContain('Location confirmed')
    await reload.findAll('button').find(button => button.text() === 'Edit details')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent + '/edit')
    expect(reload.find('[aria-label="Box activity"]').exists()).toBe(true)
    await reload.get('dialog[open]').trigger('cancel')
    expect(window.location.hash).toBe(parent + '/activity')
    expect(reload.get('[aria-label="Box activity"]').isVisible()).toBe(true)
    await reload.findAll('.local-detail-tabs button')[0].trigger('click')
    expect(window.location.hash).toBe(parent)
    expect(reload.get('.detail-meta').isVisible()).toBe(true)
    reload.unmount()
  })

  it('shows the dashboard reference layout without fabricated recents and remembers real box visits', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    const dashboard = () => wrapper.get('[aria-label="Home"]')
    expect(dashboard().text()).not.toContain('Pick up where you left off')
    expect(dashboard().text()).not.toContain('No boxes opened yet')
    expect(dashboard().text()).not.toContain('Camping tote')
    expect(dashboard().find('.comb-home-recents').exists()).toBe(false)
    expect(dashboard().find('.comb-resume').exists()).toBe(false)
    expect(wrapper.find('[aria-label="Inventory boxes"]').exists()).toBe(false)
    expect(wrapper.find('.local-workspace-bar').exists()).toBe(false)
    expect(f.fetcher.mock.calls.some(([request]) => new URL((request as Request).url).pathname === base + '/containers')).toBe(false)
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    await wrapper.get('.back').trigger('click')
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Home')!.trigger('click')
    await flushPromises()
    expect(dashboard().text()).toContain('Camping tote')
    expect(dashboard().findAll('.comb-home-recents li')).toHaveLength(1)
    expect(dashboard().text()).not.toContain('No boxes opened yet')
    wrapper.unmount()
  })

  it('moves confirmed mixed Home visits to the front without losing other recent records', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    const prefix = '#/groups/' + session.groupId
    async function visit(hash: string) {
      window.history.pushState(null, '', hash)
      window.dispatchEvent(new PopStateEvent('popstate'))
      await flushPromises()
    }
    try {
      await flushPromises()
      await visit(prefix + '/boxes/' + box.id)
      await visit(prefix + '/locations/' + room.id)
      await visit(prefix + '/items/' + item.id)
      await visit('#/home')
      const kinds = () => wrapper.findAll('.comb-home-recents button').map(row => row.attributes('data-recent-kind'))
      expect(kinds()).toEqual(['catalogue', 'location', 'container'])
      await wrapper.get('.comb-home-recents button[data-recent-kind="container"]').trigger('click')
      await flushPromises()
      await visit('#/home')
      expect(kinds()).toEqual(['container', 'catalogue', 'location'])
    } finally { wrapper.unmount() }
  })

  it('dismisses the QR dialog on cancel and restores focus to the trigger', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    try {
      await flushPromises()
      const trigger = wrapper.get('[aria-label="Scan label or barcode"]')
      await trigger.trigger('click')
      await flushPromises()
      expect(wrapper.find('dialog[open]').exists()).toBe(true)
      await wrapper.get('dialog').trigger('cancel')
      expect(wrapper.find('dialog').exists()).toBe(false)
      expect(window.location.hash).toBe('#/find')
      expect(document.activeElement).toBe(trigger.element)
      expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET' || new URL((request as Request).url).pathname === base + '/recent-views')).toBe(true)
    } finally { wrapper.unmount() }
  })

  it('uses authorized cold dashboard thumbnails and room fallback without visiting records', async () => {
    const f = fixture()
    f.signIn()
    const custom = 'data:image/jpeg;base64,YWJj'
    const gallery = roomGallery.find(entry => entry.id === 'garage')!.url!
    f.dashboardArtwork([
      { kind: 'item', id: item.id, version: item.version, thumbnail: 'YWJj', roomGalleryKey: 'garage' },
      { kind: 'location', id: room.id, version: room.version, thumbnail: null, roomGalleryKey: 'garage' },
      { kind: 'box', id: box.id, version: box.version, thumbnail: null, roomGalleryKey: 'garage' },
    ])
    window.history.replaceState(null, '', '#/home')
    const first = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(first.get('.item-art img').attributes('src')).toBe(custom)
    expect(first.get('.location-art img').attributes('src')).toBe(gallery)
    expect(first.get('.box-art .comb-recent-number').text()).toBe('42')
    expect(first.find('.box-art img').exists()).toBe(false)
    expect(first.get('.find-recent-thumbnail').attributes('src')).toBe(custom)
    const reads = () => f.fetcher.mock.calls.map(([request]) => new URL((request as Request).url).pathname)
    expect(reads().filter(path => path === base + '/find-artwork')).toHaveLength(1)
    expect(reads().some(path => path.includes('/media-links/'))).toBe(false)
    // Return to Find after authorization changes; no reuse of a stale private
    // thumbnail even if the ordinary item version has not advanced.
    await first.findAll('.nav-link').find(button => button.text() === 'Items')!.trigger('click')
    await flushPromises()
    f.dashboardArtwork([])
    await first.findAll('.nav-link').find(button => button.text() === 'Home')!.trigger('click')
    await flushPromises()
    expect(first.find('.item-art img').exists()).toBe(false)
    expect(first.find('.find-recent-thumbnail').exists()).toBe(false)
    first.unmount()
    const second = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(second.find('.item-art img').exists()).toBe(false)
    second.unmount()
  })

  it('restores recent views in a fresh authenticated app instance', async () => {
    const f = fixture()
    f.signIn()
    const first = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await first.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await first.get('.box-card').trigger('click')
    await flushPromises()
    expect(f.fetcher.mock.calls.some(([request]) => (request as Request).method === 'POST' && new URL((request as Request).url).pathname === base + '/recent-views')).toBe(true)
    first.unmount()
    window.history.replaceState(null, '', '#/home')
    const second = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(second.get('[aria-label="Home"]').text()).toContain('Camping tote')
    second.unmount()
  })



  it('explicitly identifies one grouped unit, retains total and opens its exact shareable details', async () => {
    const f = fixture()
    f.signIn()
    f.groupedIdentification()
    const parent = '#/groups/' + session.groupId + '/items/' + item.id + '/stock/'
    window.history.replaceState(null, '', parent + placement.id)
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    const detail = () => wrapper.get('[aria-label="Selected stock record"]')
    expect(detail().get('.item-quantity-value').text()).toBe('3')
    await detail().findAll('button').find(button => button.text() === 'Identify one item')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent + placement.id + '/asset')
    const form = () => wrapper.get('form[aria-label="Individual asset details"]')
    expect(form().text()).toContain('2 will remain grouped')
    expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET' ||
      new URL((request as Request).url).pathname === base + '/recent-views')).toBe(true)
    await form().get('#asset-serial').setValue('SPLIT-001')
    await form().trigger('submit')
    await flushPromises()
    const isolatedId = '018f0000-0000-7000-8000-000000000997'
    expect(window.location.hash).toBe(parent + isolatedId)
    expect(detail().get('.item-quantity-value').text()).toBe('1')
    expect(detail().text()).toContain('3 recorded across all stock')
    expect(detail().get('[aria-label="Details for this unit"]').text()).toContain('SPLIT-001')
    expect(detail().text()).toContain('Purchase & warranty')
    const writes = f.fetcher.mock.calls.map(([request]) => request as Request).filter(request => request.method === 'PATCH')
    expect(writes).toHaveLength(1)
    expect(await writes[0].clone().json()).toEqual({ serialNumber: 'SPLIT-001', modelNumber: null, identifyOne: true })
    wrapper.unmount()
    const reload = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(reload.get('[aria-label="Details for this unit"]').text()).toContain('SPLIT-001')
    reload.unmount()
  })

  it('opens the exact physical unit from box contents, shows its details and returns to the box', async () => {
    const f = fixture()
    f.signIn()
    f.showContents()
    f.individualPlacement()
    const boxLink = '#/groups/' + session.groupId + '/boxes/' + box.id
    const unitLink = '#/groups/' + session.groupId + '/items/' + item.id + '/stock/' + placement.id
    window.history.replaceState(null, '', boxLink)
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    await wrapper.get('.box-content-main .physical-item-link').trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(unitLink)
    const detail = () => wrapper.get('[aria-label="Selected stock record"]')
    expect(detail().isVisible()).toBe(true)
    expect(detail().text()).toContain('Camping tote')
    expect(detail().get('[aria-label="Details for this unit"]').text()).toContain('Serial number')
    expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET' ||
      new URL((request as Request).url).pathname === base + '/recent-views')).toBe(true)
    await detail().findAll('button').find(button => button.text() === 'Serial & model')!.trigger('click')
    await flushPromises()
    await wrapper.get('#asset-serial').setValue('BOX-UNIT-001')
    await wrapper.get('form[aria-label="Individual asset details"]').trigger('submit')
    await flushPromises()
    expect(detail().get('[aria-label="Details for this unit"]').text()).toContain('BOX-UNIT-001')
    expect(window.location.hash).toBe(unitLink)
    await wrapper.findAll('button').find(button => button.text() === '← Back to box')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(boxLink)
    expect(wrapper.get('[aria-label="Selected box details"]').isVisible()).toBe(true)
    wrapper.unmount()
  })

  it('presents the exact box in a photo-led overview without asserting physical contents', async () => {
    const f = fixture()
    f.signIn()
    f.showContents()
    const parent = '#/groups/' + session.groupId + '/boxes/' + box.id
    window.history.replaceState(null, '', parent)
    const wrapper = mount(LocalApp, { props: { api: f.api }, attachTo: document.body })
    await flushPromises()
    const detail = wrapper.get('[aria-label="Selected box details"]')
    expect(detail.find('template').exists()).toBe(false)
    const overview = detail.get('.box-overview')
    expect(overview.get('h2').isVisible()).toBe(true)
    expect(overview.get('h2').text()).toBe('Camping tote')
    expect(overview.get('[aria-label="Box number"]').text()).toBe('42')
    expect(overview.get('[aria-label="Box photos"]').text()).toContain('No box photo available')
    const fields = overview.get('.detail-meta')
    expect(fields.text()).toContain('Garage shelf')
    expect(fields.text()).toContain('yellow lid')
    expect(fields.text()).toContain('Family')
    expect(fields.text()).toContain('Unlabelled')
    expect(fields.text()).toContain('Contents unknown')
    expect(fields.text()).toContain('Recorded placements')
    expect(fields.get('.item-quantity-value').text()).toBe('1')
    expect(detail.get('.content-list').text()).toContain('×2')
    expect(detail.get('[aria-label="Physical location confirmation"]').text()).toContain('not its contents')
    const actions = overview.get('[aria-label="Box actions"]')
    for (const name of ['Move box', 'Add items to box', 'Print QR label']) {
      expect(actions.findAll('button').find(button => button.text() === name)?.isVisible()).toBe(true)
    }
    expect(wrapper.get('nav[aria-label="Main navigation"]').isVisible()).toBe(true)
    await actions.findAll('button').find(button => button.text() === 'Print QR label')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent + '/print-label')
    expect(detail.find('[aria-label="QR label preview"]').exists()).toBe(true)
    await wrapper.get('dialog[open]').trigger('cancel')
    expect(window.location.hash).toBe(parent)
    expect(overview.get('h2').isVisible()).toBe(true)
    expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET' ||
      new URL((request as Request).url).pathname === base + '/recent-views')).toBe(true)
    wrapper.unmount()
  })

  it('opens a shared box URL after sign-in and retains it on reload without starting packing', async () => {
    const f = fixture()
    const link = '#/groups/' + session.groupId + '/boxes/' + box.id
    window.history.replaceState(null, '', link)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(wrapper.find('[aria-label="Selected box details"]').exists()).toBe(false)
    await wrapper.get('#local-username').setValue('owner')
    await wrapper.get('#local-password').setValue('fixture password')
    await wrapper.get('.local-login').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[aria-label="Selected box details"]').text()).toContain('Camping tote')
    expect(window.location.hash).toBe(link)
    wrapper.unmount()
    const reload = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(reload.get('[aria-label="Selected box details"]').text()).toContain('Camping tote')
    expect(f.fetcher.mock.calls.some(([request]) => (request as Request).method === 'POST' && new URL((request as Request).url).pathname.includes('/packing-session'))).toBe(false)
    reload.unmount()
  })

  it('opens a packing workflow link after login without starting a session, then explicitly starts and returns to the box', async () => {
    const f = fixture()
    const parent = '#/groups/' + session.groupId + '/boxes/' + box.id
    const link = parent + '/pack'
    window.history.replaceState(null, '', link)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(wrapper.find('[aria-label="Selected box details"]').exists()).toBe(false)
    await wrapper.get('#local-username').setValue('owner')
    await wrapper.get('#local-password').setValue('fixture password')
    await wrapper.get('.local-login').trigger('submit')
    await flushPromises()
    const writes = () => f.fetcher.mock.calls.map(([request]) => request as Request).filter(request =>
      request.method !== 'GET' && new URL(request.url).pathname.startsWith(base) &&
      new URL(request.url).pathname !== base + '/recent-views')
    expect(window.location.hash).toBe(link)
    expect(wrapper.get('[aria-label="Selected box details"]').text()).toContain('Camping tote')
    expect(wrapper.get('[aria-label="Packing entry"]').text()).toContain('Add items to box')
    expect(wrapper.find('[aria-label="Quick packing"]').exists()).toBe(false)
    expect(writes()).toHaveLength(0)
    wrapper.unmount()
    const reload = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(reload.find('[aria-label="Packing entry"]').exists()).toBe(true)
    expect(writes()).toHaveLength(0)
    await reload.findAll('button').find(button => button.text() === 'Add items to box')!.trigger('click')
    await flushPromises()
    expect(reload.find('[aria-label="Quick packing"]').exists()).toBe(true)
    expect(window.location.hash).toBe(link)
    expect(writes()).toHaveLength(1)
    expect(new URL(writes()[0].url).pathname).toBe(base + '/packing-session/boxes')
    await reload.findAll('button').find(button => button.text() === 'Pause')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent)
    expect(reload.get('[aria-label="Selected box details"]').text()).toContain('Camping tote')
    expect(writes()).toHaveLength(1)
    reload.unmount()
  })

  it('exposes a copyable packing entry from box details and uses the task URL during packing', async () => {
    const f = fixture()
    f.signIn()
    const parent = '#/groups/' + session.groupId + '/boxes/' + box.id
    window.history.replaceState(null, '', parent)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(wrapper.get('[aria-label="Open packing link"]').attributes('href')).toBe(parent + '/pack')
    await wrapper.findAll('button').find(button => button.text() === 'Add items to box')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(parent + '/pack')
    expect(wrapper.find('[aria-label="Quick packing"]').exists()).toBe(true)
    window.history.replaceState(null, '', '#/find')
    window.dispatchEvent(new PopStateEvent('popstate'))
    await flushPromises()
    expect(window.location.hash).toBe('#/find')
    expect(wrapper.find('[aria-label="Quick packing"]').exists()).toBe(false)
    expect(wrapper.get('[aria-label="Packing, 1 box open"]').get('.comb-packing-number').text()).toBe('42')
    wrapper.unmount()
  })

  it('keeps a location edit draft locked against section, Home and browser navigation', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      const nav = (name: string) => wrapper.findAll('.nav-link').find(button => button.text() === name)!
      await nav('Locations').trigger('click')
      await flushPromises()
      await wrapper.get('.local-reference-manager li button').trigger('click')
      const link = '#/groups/' + session.groupId + '/locations/' + room.id + '/edit'
      expect(window.location.hash).toBe(link)
      await wrapper.get('#reference-name').setValue('Private location draft')
      expect(nav('Items').attributes('disabled')).toBeDefined()
      await nav('Items').trigger('click')
      expect(window.location.hash).toBe(link)
      await wrapper.get('a[aria-label="Comb home"]').trigger('click')
      expect(window.location.hash).toBe(link)
      expect(wrapper.text()).toContain('Finish or cancel the current action before navigating.')
      window.history.replaceState(null, '', '#/items')
      window.dispatchEvent(new PopStateEvent('popstate'))
      await flushPromises()
      expect(window.location.hash).toBe(link)
      expect((wrapper.get('#reference-name').element as HTMLInputElement).value).toBe('Private location draft')
      await wrapper.get('dialog[open]').trigger('cancel')
      await flushPromises()
      expect(window.location.hash).toBe('#/locations')
      expect(nav('Items').attributes('disabled')).toBeUndefined()
      await wrapper.get('a[aria-label="Comb home"]').trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe('#/home')
      expect(f.fetcher.mock.calls.some(([request]) => (request as Request).method === 'PATCH')).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('keeps both placement tasks locked against section, Home and browser navigation until Done', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      const nav = (name: string) => wrapper.findAll('.nav-link').find(button => button.text() === name)!
      for (const entry of [
        { button: 'Place box — box first', route: 'place-box-first', title: 'Move box — box first' },
        { button: 'Place boxes — location first', route: 'place-location-first', title: 'Move boxes — place first' },
      ]) {
        await nav('Locations').trigger('click')
        await flushPromises()
        await wrapper.findAll('button').find(button => button.text() === entry.button)!.trigger('click')
        await flushPromises()
        const link = '#/groups/' + session.groupId + '/locations/' + entry.route
        const panel = () => wrapper.get('[aria-label="Move box by scan"]')
        expect(window.location.hash).toBe(link)
        expect(nav('Items').attributes('disabled')).toBeDefined()
        await nav('Items').trigger('click')
        expect(window.location.hash).toBe(link)
        await wrapper.get('a[aria-label="Comb home"]').trigger('click')
        expect(window.location.hash).toBe(link)
        expect(wrapper.text()).toContain('Finish or cancel the current action before navigating.')
        window.history.replaceState(null, '', '#/items')
        window.dispatchEvent(new PopStateEvent('popstate'))
        await flushPromises()
        expect(window.location.hash).toBe(link)
        expect(panel().text()).toContain(entry.title)
        await panel().findAll('button').find(button => button.text() === 'Done')!.trigger('click')
        await flushPromises()
        expect(window.location.hash).toBe('#/locations')
        expect(nav('Items').attributes('disabled')).toBeUndefined()
        await wrapper.get('a[aria-label="Comb home"]').trigger('click')
        await flushPromises()
        expect(window.location.hash).toBe('#/home')
      }
      expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET' ||
        new URL((request as Request).url).pathname === base + '/recent-views')).toBe(true)
    } finally { wrapper.unmount() }
  })

  it('does not mount a stale location view after leaving an unresolved scoped location link', async () => {
    const f = fixture()
    f.signIn()
    let release!: () => void
    f.delayLabelLookup(new Promise<void>(resolve => { release = resolve }))
    const link = '#/groups/' + session.groupId + '/locations/' + room.id
    window.history.replaceState(null, '', link)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      expect(wrapper.text()).toContain('Opening shared link…')
      await wrapper.get('a[aria-label="Comb home"]').trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe('#/home')
      release()
      await flushPromises()
      expect(window.location.hash).toBe('#/home')
      expect(wrapper.find('[aria-label="Location details"]').exists()).toBe(false)
      expect(wrapper.find('.local-reference-manager').exists()).toBe(false)
      expect(wrapper.find('#modern-search').exists()).toBe(true)
    } finally { release(); wrapper.unmount() }
  })

  it('retains a box edit draft against section, Home and browser navigation', async () => {
    const f = fixture()
    f.signIn()
    const parent = '#/groups/' + session.groupId + '/boxes/' + box.id
    window.history.replaceState(null, '', parent)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      const nav = (name: string) => wrapper.findAll('.nav-link').find(button => button.text() === name)!
      await wrapper.findAll('button').find(button => button.text() === 'Edit details')!.trigger('click')
      const link = parent + '/edit'
      await wrapper.get('#box-label').setValue('Unsubmitted box draft')
      expect(window.location.hash).toBe(link)
      expect(nav('Items').attributes('disabled')).toBeDefined()
      await nav('Items').trigger('click')
      await wrapper.get('a[aria-label="Comb home"]').trigger('click')
      expect(window.location.hash).toBe(link)
      expect(wrapper.text()).toContain('Finish or cancel the current action before navigating.')
      window.history.replaceState(null, '', '#/items')
      window.dispatchEvent(new PopStateEvent('popstate'))
      await flushPromises()
      expect(window.location.hash).toBe(link)
      expect((wrapper.get('#box-label').element as HTMLInputElement).value).toBe('Unsubmitted box draft')
      await wrapper.get('.local-container-form button.small-action').trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe(parent)
      expect(nav('Items').attributes('disabled')).toBeUndefined()
      await wrapper.get('a[aria-label="Comb home"]').trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe('#/home')
      expect(f.fetcher.mock.calls.some(([request]) => (request as Request).method === 'PATCH')).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('allows navigation during a pending addition and resumes with identical request and key', async () => {
    const f = fixture()
    f.signIn()
    localStorage.clear()
    let releaseAdd!: () => void
    f.delayPackingAdd(new Promise<void>(resolve => { releaseAdd = resolve }))
    const parent = '#/groups/' + session.groupId + '/boxes/' + box.id
    window.history.replaceState(null, '', parent)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    const requests = () => f.fetcher.mock.calls.map(([request]) => request as Request).filter(request =>
      request.method === 'POST' && new URL(request.url).pathname === base + '/containers/' + box.id + '/placements')
    try {
      await flushPromises()
      await wrapper.findAll('button').find(button => button.text() === 'Add items to box')!.trigger('click')
      await flushPromises()
      const panel = () => wrapper.get('[aria-label="Quick packing"]')
      expect(wrapper.findAll('.nav-link').find(button => button.text() === 'Items')!.attributes('disabled')).toBeUndefined()
      await panel().findAll('button').find(button => button.text() === 'Add item')!.trigger('click')
      await flushPromises()
      const sheet = () => panel().get('[aria-label="Quick capture"]')
      await sheet().findAll('button').find(button => button.text() === 'Skip photo')!.trigger('click')
      await sheet().get('#capture-what').setValue('Lantern')
      await sheet().get('#capture-what').trigger('keydown', { key: 'Enter' })
      await flushPromises()
      await sheet().findAll('[role="option"]').find(option => option.text().includes('Lantern · add another'))!.trigger('click')
      await sheet().get('.comb-capture-form').trigger('submit')
      await flushPromises()
      expect(requests()).toHaveLength(1)
      expect(sheet().get('fieldset').attributes('disabled')).toBeDefined()
      await wrapper.get('a[aria-label="Comb home"]').trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe('#/home')
      expect(wrapper.find('[aria-label="Quick packing"]').exists()).toBe(false)
      releaseAdd()
      await flushPromises()
      const pill = wrapper.get('[aria-label="Packing, 1 box open"]')
      expect(pill.get('.comb-packing-number').text()).toBe('42')
      await pill.trigger('click')
      await flushPromises()
      expect(panel().text()).toContain("An earlier save couldn't be confirmed")
      await panel().findAll('button').find(button => button.text() === 'Retry')!.trigger('click')
      await flushPromises()
      expect(requests()).toHaveLength(2)
      expect(requests()[0].headers.get('Idempotency-Key')).toBeTruthy()
      expect(requests()[1].headers.get('Idempotency-Key')).toBe(requests()[0].headers.get('Idempotency-Key'))
      expect(await requests()[1].clone().json()).toEqual(await requests()[0].clone().json())
    } finally { releaseAdd(); wrapper.unmount(); localStorage.clear() }
  })

  it('opens another box in the same session without a navigation lock', async () => {
    const f = fixture()
    f.signIn()
    f.packingElsewhere()
    const parent = '#/groups/' + session.groupId + '/boxes/' + box.id
    window.history.replaceState(null, '', parent)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      await wrapper.findAll('button').find(button => button.text() === 'Add items to box')!.trigger('click')
      await flushPromises()
      expect(wrapper.find('dialog[open]').exists()).toBe(false)
      expect(wrapper.findAll('.nav-link').find(button => button.text() === 'Items')!.attributes('disabled')).toBeUndefined()
      expect(wrapper.get('[role="tablist"][aria-label="Open boxes"]').findAll('[role="tab"]')).toHaveLength(2)
      expect(wrapper.get('[aria-label="Quick packing"] .comb-pack-box .box-number-large').text()).toBe('42')
      await wrapper.get('[aria-label="Quick packing"]').findAll('button').find(button => button.text() === 'Pause')!.trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe(parent)
    } finally { wrapper.unmount() }
  })

  it('ignores a stale box detail response after navigating away from its scoped link', async () => {
    const f = fixture()
    f.signIn()
    let release!: () => void
    f.delayBoxDetail(new Promise<void>(resolve => { release = resolve }))
    const link = '#/groups/' + session.groupId + '/boxes/' + box.id
    window.history.replaceState(null, '', link)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    try {
      await flushPromises()
      expect(wrapper.text()).toContain('Opening box…')
      await wrapper.get('a[aria-label="Comb home"]').trigger('click')
      await flushPromises()
      expect(window.location.hash).toBe('#/home')
      release()
      await flushPromises()
      expect(window.location.hash).toBe('#/home')
      expect(wrapper.find('[aria-label="Selected box details"]').exists()).toBe(false)
      expect(wrapper.find('[aria-label="Quick packing"]').exists()).toBe(false)
      expect(wrapper.find('#modern-search').exists()).toBe(true)
    } finally { release(); wrapper.unmount() }
  })

  it('opens both scoped scan workflows directly and restores Locations on Done', async () => {
    const f = fixture()
    f.signIn()
    const prefix = '#/groups/' + session.groupId + '/locations/'
    window.history.replaceState(null, '', prefix + 'place-location-first')
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    const panel = () => wrapper.get('[aria-label="Move box by scan"]')
    expect(panel().text()).toContain('Move boxes — place first')
    expect(panel().get('#scan-placement-location').attributes('role')).toBe('combobox')
    await panel().findAll('button').find(button => button.text() === 'Done')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe('#/locations')
    await wrapper.findAll('button').find(button => button.text() === 'Place box — box first')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(prefix + 'place-box-first')
    expect(panel().text()).toContain('Move box — box first')
    expect(panel().get('#scan-placement-box-query').attributes('role')).toBe('combobox')
    wrapper.unmount()
    const reload = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(reload.get('[aria-label="Move box by scan"]').text()).toContain('Move box — box first')
    expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET' ||
      new URL((request as Request).url).pathname === base + '/recent-views')).toBe(true)
    await reload.get('[aria-label="Move box by scan"]').findAll('button').find(button => button.text() === 'Done')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe('#/locations')
    window.history.replaceState(null, '', '#/groups/' + box.id + '/locations/place-box-first')
    window.dispatchEvent(new PopStateEvent('popstate'))
    await flushPromises()
    expect(reload.text()).toContain('different household')
    expect(reload.find('[aria-label="Move box by scan"]').exists()).toBe(false)
    reload.unmount()
  })

  it('restores linked box edit, move and print dialogs without performing an action', async () => {
    const f = fixture()
    f.signIn()
    const popup = vi.spyOn(window, 'open').mockReturnValue(null)
    const parent = '#/groups/' + session.groupId + '/boxes/' + box.id
    for (const [action, text] of [['edit', 'Edit box details'], ['move', 'Move box'], ['print-label', 'Print QR label']]) {
      window.history.replaceState(null, '', parent + '/' + action)
      const wrapper = mount(LocalApp, { props: { api: f.api } })
      await flushPromises()
      expect(wrapper.get('[aria-label="Selected box details"]').text()).toContain('Camping tote')
      expect(wrapper.get('dialog[open]').text()).toContain(text)
      expect(window.location.hash).toBe(parent + '/' + action)
      await wrapper.get('dialog[open]').trigger('cancel')
      await flushPromises()
      expect(wrapper.find('dialog[open]').exists()).toBe(false)
      expect(window.location.hash).toBe(parent)
      wrapper.unmount()
    }
    expect(popup).not.toHaveBeenCalled()
    expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET' ||
      new URL((request as Request).url).pathname === base + '/recent-views')).toBe(true)
  })

  it('rejects foreign and unknown box action links without opening a dialog', async () => {
    const f = fixture()
    f.signIn()
    for (const [groupId, id, message] of [[room.id, box.id, 'different household'],
      [session.groupId, room.id, 'Box could not be opened']]) {
      window.history.replaceState(null, '', '#/groups/' + groupId + '/boxes/' + id + '/edit')
      const wrapper = mount(LocalApp, { props: { api: f.api } })
      await flushPromises()
      expect(wrapper.text()).toContain(message)
      expect(wrapper.find('dialog[open]').exists()).toBe(false)
      wrapper.unmount()
    }
  })

  it('restores location and catalogue action links after login without writing or printing', async () => {
    const f = fixture()
    const popup = vi.spyOn(window, 'open').mockReturnValue(null)
    const prefix = '#/groups/' + session.groupId
    const cases = [
      { parent: prefix + '/locations/' + room.id, operation: 'edit', detail: 'Location details', title: 'Edit location' },
      { parent: prefix + '/locations/' + room.id, operation: 'print-label', detail: 'Location details', title: 'Print QR label' },
      { parent: prefix + '/items/' + item.id, operation: 'edit', detail: 'Item information', title: 'Edit catalogue item' },
      { parent: prefix + '/items/' + item.id, operation: 'edit-text', detail: 'Item information', title: 'Edit description & notes' },
    ]
    for (const [index, test] of cases.entries()) {
      const link = test.parent + '/' + test.operation
      window.history.replaceState(null, '', link)
      const wrapper = mount(LocalApp, { props: { api: f.api } })
      await flushPromises()
      if (index === 0) {
        expect(wrapper.find('dialog[open]').exists()).toBe(false)
        await wrapper.get('#local-username').setValue('owner')
        await wrapper.get('#local-password').setValue('fixture password')
        await wrapper.get('.local-login').trigger('submit')
        await flushPromises()
      }
      expect(wrapper.find('[aria-label="' + test.detail + '"]').exists()).toBe(true)
      expect(wrapper.get('dialog[open]').text()).toContain(test.title)
      expect(window.location.hash).toBe(link)
      await wrapper.get('dialog[open]').trigger('cancel')
      await flushPromises()
      expect(wrapper.find('dialog[open]').exists()).toBe(false)
      expect(window.location.hash).toBe(test.parent)
      if (test.operation === 'edit-text') {
        await wrapper.get('[aria-label="Item information"] .text-button').trigger('click')
        await flushPromises()
        await wrapper.get('.item-name-link').trigger('click')
        await flushPromises()
        expect(wrapper.find('dialog[open]').exists()).toBe(false)
        expect(window.location.hash).toBe(test.parent)
      }
      wrapper.unmount()
    }
    expect(popup).not.toHaveBeenCalled()
    expect(f.fetcher.mock.calls.every(([request]) => {
      const url = new URL((request as Request).url)
      return (request as Request).method === 'GET' || !url.pathname.startsWith(base) ||
        url.pathname === base + '/recent-views'
    })).toBe(true)
    popup.mockRestore()
  })

  it('rejects foreign and missing reference action records without opening an editor', async () => {
    const f = fixture()
    f.signIn()
    for (const [group, kind, id, message] of [
      [box.id, 'items', item.id, 'different household'],
      [session.groupId, 'items', room.id, 'Item information could not be loaded'],
      [session.groupId, 'locations', item.id, 'Location could not be opened'],
    ]) {
      window.history.replaceState(null, '', '#/groups/' + group + '/' + kind + '/' + id + '/edit')
      const wrapper = mount(LocalApp, { props: { api: f.api } })
      await flushPromises()
      expect(wrapper.text()).toContain(message)
      expect(wrapper.find('dialog[open]').exists()).toBe(false)
      wrapper.unmount()
    }
  })

  it('opens item and location links by identity and follows browser navigation', async () => {
    const f = fixture()
    f.signIn()
    const prefix = '#/groups/' + session.groupId
    window.history.replaceState(null, '', prefix + '/items/' + item.id)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(wrapper.get('[aria-label="Item information"]').text()).toContain('Lantern')
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Locations')!.trigger('click')
    await flushPromises()
    await wrapper.findAll('.local-location-tree button').find(button => button.text() === 'Details')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(prefix + '/locations/' + room.id)
    const navigateHistory = async (hash: string) => {
      window.history.replaceState(null, '', hash)
      window.dispatchEvent(new PopStateEvent('popstate'))
      await flushPromises()
    }
    await navigateHistory(prefix + '/items/' + item.id)
    expect(wrapper.get('[aria-label="Item information"]').text()).toContain('Lantern')
    await navigateHistory(prefix + '/locations/' + room.id)
    expect(wrapper.get('[aria-label="Location details"]').text()).toContain('Garage shelf')
    await navigateHistory('#/groups/' + box.id + '/boxes/' + box.id)
    expect(wrapper.text()).toContain('different household')
    expect(wrapper.find('[aria-label="Selected box details"]').exists()).toBe(false)
    await navigateHistory(prefix + '/locations/' + item.id)
    expect(wrapper.text()).toContain('Location could not be opened')
    wrapper.unmount()
  })

  it('keeps the current detail and edit draft when browser navigation would abandon an action', async () => {
    const f = fixture()
    f.signIn()
    const link = '#/groups/' + session.groupId + '/boxes/' + box.id
    window.history.replaceState(null, '', link)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === 'Edit details')!.trigger('click')
    window.history.replaceState(null, '', '#/find')
    window.dispatchEvent(new PopStateEvent('popstate'))
    await flushPromises()
    expect(window.location.hash).toBe(link + '/edit')
    expect(wrapper.text()).toContain('Finish or cancel')
    expect(wrapper.find('.local-container-form').exists()).toBe(true)
    wrapper.unmount()
  })

  it('uses the Find search and QR control to select a packing box without starting a write', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('#modern-search').setValue('Camping')
    await wrapper.get('form[role="search"]').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Matching boxes')
    expect(f.fetcher.mock.calls.some(([request]) => {
      const url = new URL((request as Request).url)
      return url.pathname === base + '/containers' && url.searchParams.get('q') === 'Camping'
    })).toBe(true)
    await wrapper.get('[aria-label="Scan label or barcode"]').trigger('click')
    await wrapper.get('#local-qr-code').setValue(labelCode('location', room))
    await wrapper.get('.local-label-lookup form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Scan a box label.')
    await wrapper.get('#local-qr-code').setValue(labelCode('container', box))
    await wrapper.get('.local-label-lookup form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[aria-label="Selected box details"]').text()).toContain('Camping tote')
    expect(wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.attributes('aria-current')).toBe('page')
    expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET' || new URL((request as Request).url).pathname === base + '/recent-views')).toBe(true)
    wrapper.unmount()
  })

  it('opens shared scanner entries without requesting camera access or restoring a scan', async () => {
    const f = fixture()
    const prefix = '#/groups/' + session.groupId
    for (const [index, page] of ['find', 'pack'].entries()) {
      const link = prefix + '/' + page + '/scan'
      window.history.replaceState(null, '', link)
      const wrapper = mount(LocalApp, { props: { api: f.api } })
      await flushPromises()
      if (index === 0) {
        expect(wrapper.find('dialog[open]').exists()).toBe(false)
        await wrapper.get('#local-username').setValue('owner')
        await wrapper.get('#local-password').setValue('fixture password')
        await wrapper.get('.local-login').trigger('submit')
        await flushPromises()
      }
      expect(wrapper.find('dialog[open]').exists()).toBe(true)
      expect(wrapper.getComponent(LocalCameraScanner).props('autoStart')).toBe(false)
      expect((wrapper.get('#local-qr-code').element as HTMLInputElement).value).toBe('')
      expect(window.location.hash).toBe(link)
      await wrapper.get('#local-qr-code').setValue('Private unsubmitted label')
      expect(window.location.hash).toBe(link)
      await wrapper.get('dialog[open]').trigger('cancel')
      expect(window.location.hash).toBe('#/' + page)
      expect(wrapper.find('dialog[open]').exists()).toBe(false)
      wrapper.unmount()
      window.history.replaceState(null, '', link)
      const reload = mount(LocalApp, { props: { api: f.api } })
      await flushPromises()
      expect((reload.get('#local-qr-code').element as HTMLInputElement).value).toBe('')
      expect(reload.getComponent(LocalCameraScanner).props('autoStart')).toBe(false)
      reload.unmount()
    }
    expect(f.fetcher.mock.calls.every(([request]) => {
      const url = new URL((request as Request).url)
      return (request as Request).method === 'GET' || !url.pathname.startsWith(base)
    })).toBe(true)
  })

  it('rejects foreign scoped detail and scanner links without opening their views', async () => {
    const f = fixture()
    f.signIn()
    for (const suffix of ['/find/scan', '/pack/scan', '/items/' + item.id + '/history', '/boxes/' + box.id + '/activity']) {
      window.history.replaceState(null, '', '#/groups/' + room.id + suffix)
      const wrapper = mount(LocalApp, { props: { api: f.api } })
      await flushPromises()
      expect(wrapper.text()).toContain('different household')
      expect(wrapper.find('dialog[open]').exists()).toBe(false)
      expect(wrapper.find('[aria-label="Item activity"]').exists()).toBe(false)
      expect(wrapper.find('[aria-label="Box activity"]').exists()).toBe(false)
      wrapper.unmount()
    }
  })

  it('opens a scoped QR search directly from the Find search bar', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.get('form[role="search"] [aria-label="Scan label or barcode"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('dialog[aria-modal="true"]').attributes('open')).toBeDefined()
    expect(wrapper.getComponent(LocalCameraScanner).props('autoStart')).toBe(true)
    expect(window.location.hash).toBe('#/groups/' + session.groupId + '/find/scan')
    wrapper.getComponent(LocalCameraScanner).vm.$emit('code', labelCode('container', box))
    await flushPromises()
    expect(wrapper.get('[aria-label="Selected box details"]').text()).toContain('Camping tote')
    expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET' || new URL((request as Request).url).pathname === base + '/recent-views')).toBe(true)
    wrapper.unmount()
  })
  it('finds exact scanned barcode stock and duplicate product definitions, with a shareable read-only route', async () => {
    const f = fixture()
    f.signIn()
    f.barcodeItems()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.get('[aria-label="Scan label or barcode"]').trigger('click')
    expect(wrapper.getComponent(LocalCameraScanner).props('productCodes')).toBe(true)
    wrapper.getComponent(LocalCameraScanner).vm.$emit('code', '000123')
    await flushPromises()
    const link = '#/groups/' + session.groupId + '/find/barcode/000123'
    expect(window.location.hash).toBe(link)
    expect(wrapper.find('[aria-label="Find landing"]').exists()).toBe(false)
    expect(wrapper.get('[aria-label="Item results"]').text()).toContain('Stock with exact barcode 000123')
    const products = wrapper.get('[aria-label="Exact barcode product matches"]')
    expect(products.text()).toContain('Second matching product')
    expect(products.text()).not.toContain('Substring only')
    expect(wrapper.find('[aria-label="Descriptive box results"]').exists()).toBe(false)
    const paths = f.fetcher.mock.calls.map(([request]) => new URL((request as Request).url))
    expect(paths.some(url => url.pathname.endsWith('/stock/by-barcode') && url.searchParams.get('q') === '000123')).toBe(true)
    expect(paths.some(url => url.pathname === base + '/search')).toBe(false)
    expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET')).toBe(true)
    await wrapper.get('[aria-label="Item results"] .physical-item-link').trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe('#/groups/' + session.groupId + '/items/' + item.id + '/stock/' + placement.id)
    await wrapper.findAll('button').find(button => button.text().includes('Back to search results'))!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(link)
    expect(wrapper.get('[aria-label="Exact barcode product matches"]').text()).toContain('Second matching product')
    wrapper.unmount()
    const reload = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(reload.get('[aria-label="Item results"]').text()).toContain('Stock with exact barcode 000123')
    reload.unmount()
  })

  it('finds stock and its Type by a secondary barcode without assuming upc is that code', async () => {
    const f = fixture()
    f.signIn()
    f.secondaryBarcode()
    window.location.hash = '#/groups/' + session.groupId + '/find/barcode/000456'
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(wrapper.get('[aria-label="Item results"]').text()).toContain('Stock with exact barcode 000456')
    expect(wrapper.get('[aria-label="Exact barcode product matches"]').text()).toContain('Lantern')
    expect(wrapper.find('[aria-label="Descriptive box results"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('offers explicit creation for an unknown scanned barcode, prefills the exact code and cancels without writing', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.get('[aria-label="Scan label or barcode"]').trigger('click')
    await wrapper.get('#local-qr-code').setValue('000999')
    await wrapper.get('.local-label-lookup form').trigger('submit')
    await flushPromises()
    const link = '#/groups/' + session.groupId + '/find/barcode/000999'
    expect(window.location.hash).toBe(link)
    await wrapper.get('[aria-label="Exact barcode product matches"] .local-primary').trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(link + '/new')
    expect((wrapper.get('#pack-create-upc').element as HTMLInputElement).value).toBe('000999')
    expect(wrapper.get('#pack-create-upc').attributes('readonly')).toBeDefined()
    await wrapper.findAll('button').find(button => button.text() === 'Cancel creation')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe(link)
    expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET')).toBe(true)
    wrapper.unmount()
  })

  it('Find shows one attributed suggestion on a local miss and prefills the editable creation flow', async () => {
    const f = fixture()
    f.signIn()
    f.productLookup({
      code: '000999', source: 'openfoodfacts', cached: false,
      household: { types: [], typeCount: 0, stock: [], stockCount: 0 }, global: [],
      suggestion: { name: 'Sample oats', brand: 'Sample pantry', quantity: '400 g' },
      attribution: { text: 'Open Food Facts', url: 'https://world.openfoodfacts.org/product/000999', licenseUrl: 'https://opendatacommons.org/licenses/odbl/' },
      attempts: [{ provider: 'openfoodfacts', outcome: 'hit' }],
    })
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.get('[aria-label="Scan label or barcode"]').trigger('click')
    await wrapper.get('#local-qr-code').setValue('000999')
    await wrapper.get('.local-label-lookup form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.barcode-suggestion').text()).toContain('Sample oats · Sample pantry · 400 g')
    await wrapper.get('.barcode-suggestion button').trigger('click')
    await flushPromises()
    expect((wrapper.get('#pack-create-name').element as HTMLInputElement).value).toBe('Sample oats · Sample pantry · 400 g')
    await wrapper.get('#pack-create-name').setValue('Edited oats')
    await wrapper.findAll('button').find(button => button.text() === 'Cancel creation')!.trigger('click')
    expect(wrapper.find('.barcode-suggestion').exists()).toBe(true)
    expect(f.fetcher.mock.calls.filter(([request]) => (request as Request).url.endsWith('/lookup'))).toHaveLength(1)
    expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET')).toBe(true)
    wrapper.unmount()
  })

  it('opens the unknown barcode creation link read-only, and refuses creation from a known barcode link', async () => {
    const f = fixture()
    f.signIn()
    f.barcodeItems()
    const parent = '#/groups/' + session.groupId + '/find/barcode/'
    window.history.replaceState(null, '', parent + '000999/new')
    const unknown = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect((unknown.get('#pack-create-upc').element as HTMLInputElement).value).toBe('000999')
    unknown.unmount()
    window.history.replaceState(null, '', parent + '000123/new')
    const known = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(known.find('#pack-create-upc').exists()).toBe(false)
    expect(window.location.hash).toBe(parent + '000123')
    expect(known.text()).toContain('already has matching records')
    expect(f.fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET')).toBe(true)
    known.unmount()
  })

  it('opens a location from Find QR with manual fallback', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.get('[aria-label="Scan label or barcode"]').trigger('click')
    await wrapper.get('#local-qr-code').setValue(labelCode('location', room))
    await wrapper.get('.local-label-lookup form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[aria-label="Location details"]').text()).toContain('Garage shelf')
    wrapper.unmount()
  })

  it('keeps QR and placement actions out of Find and opens location details from Locations', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    const nav = (name: string) => wrapper.findAll('.nav-link').find(button => button.text() === name)!
    expect(wrapper.text()).not.toContain('Find by label')
    expect(wrapper.text()).not.toContain('Place box — box first')
    await nav('Labels').trigger('click')
    expect(wrapper.text()).toContain('Find by label')
    expect(wrapper.find('#modern-search').exists()).toBe(true)
    await nav('Locations').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Location hierarchy')
    expect(wrapper.text()).toContain('Place box — box first')
    await wrapper.findAll('.local-location-tree button').find(button => button.text() === 'Details')!.trigger('click')
    expect(wrapper.get('[aria-label="Location details"]').text()).toContain('Garage shelf')
    expect(wrapper.get('[aria-label="Location details"]').text()).toContain('Print QR label')
    await flushPromises()
    expect(wrapper.get('[aria-label="Room image"]').text()).toContain('No room image selected.')
    expect(f.fetcher.mock.calls.some(([request]) => new URL((request as Request).url).pathname === base + '/locations/' + room.id + '/gallery')).toBe(true)
    const expected = wrapper.get('[aria-label="Expected boxes"]')
    expect(expected.text()).toContain('Camping tote')
    expect(expected.text()).toContain('Not physically confirmed at this location')
    expect(f.fetcher.mock.calls.some(([request]) => new URL((request as Request).url).pathname === base + '/locations/' + room.id + '/containers')).toBe(true)
    wrapper.unmount()
  })

  it('keeps navigation visible and highlights each active section, including during editing', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    const nav = (text: string) => wrapper.findAll('.nav-link').find(button => button.text() === text)!
    await nav('Locations').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.nav-link')).toHaveLength(7)
    expect(nav('Locations').attributes('aria-current')).toBe('page')
    expect(nav('Pack').attributes('aria-current')).toBeUndefined()
    await nav('Items').trigger('click')
    await flushPromises()
    expect(nav('Items').attributes('aria-current')).toBe('page')
    expect(wrapper.get('.local-reference-manager').text()).toContain('Lantern')
    await wrapper.get('.local-reference-manager button.local-primary').trigger('click')
    expect(wrapper.findAll('.nav-link')).toHaveLength(7)
    expect(nav('Locations').attributes('disabled')).toBeDefined()
    await wrapper.findAll('.local-reference-manager form button').find(button => button.text() === 'Cancel')!.trigger('click')
    expect(nav('Locations').attributes('disabled')).toBeUndefined()
    await nav('Find').trigger('click')
    await flushPromises()
    expect(nav('Find').attributes('aria-current')).toBe('page')
    expect(wrapper.find('#modern-search').exists()).toBe(true)
    wrapper.unmount()
  })

  it('offers distinct add, move and item edit actions from a box, and returns after shared item edit', async () => {
    const f = fixture()
    f.signIn()
    f.showContents()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    const detail = wrapper.get('[aria-label="Selected box details"]')
    expect(detail.text()).toContain('Add items to box')
    expect(detail.text()).toContain('Move box')
    expect(detail.text()).not.toContain('Add newly counted items')
    expect(detail.get('.content-list').text()).toContain('Move items')
    await detail.findAll('button').find(button => button.text() === 'Move items')!.trigger('click')
    await flushPromises()
    expect(window.location.hash).toBe('#/groups/' + session.groupId + '/items/' + item.id + '/stock/' + placement.id + '/move')
    await wrapper.get('dialog[open]').trigger('cancel')
    await flushPromises()
    expect(window.location.hash).toBe('#/groups/' + session.groupId + '/boxes/' + box.id)
    await detail.findAll('button').find(button => button.text() === 'Edit shared product details')!.trigger('click')
    await flushPromises()
    expect((wrapper.get('#reference-name').element as HTMLInputElement).value).toBe('Lantern')
    expect(window.location.hash).toBe('#/groups/' + session.groupId + '/items/' + item.id + '/edit')
    expect(wrapper.text()).toContain('Changes to this item definition apply wherever the item is recorded.')
    await wrapper.get('#reference-name').setValue('LED lantern')
    await wrapper.get('.local-reference-manager form').trigger('submit')
    await flushPromises()
    const request = f.fetcher.mock.calls.map(([request]) => request as Request).find(request => request.method === 'PATCH')!
    expect(new URL(request.url).pathname).toBe(base + '/catalogue-items/' + item.id)
    expect(request.headers.get('If-Match')).toBe('"1"')
    expect(await request.json()).toEqual({ name: 'LED lantern' })
    expect(wrapper.find('dialog[open]').exists()).toBe(false)
    expect(wrapper.get('[aria-label="Selected box details"]').text()).toContain('LED lantern')
    expect(window.location.hash).toBe('#/groups/' + session.groupId + '/boxes/' + box.id)
    expect(wrapper.get('.content-list').text()).toContain('×2')
    wrapper.unmount()
  })
})


describe('explicit physical location confirmation', () => {
  it('opens a confirmation link after sign-in but requires a fresh status and explicit physical sighting', async () => {
    const f = fixture()
    const parent = '#/groups/' + session.groupId + '/boxes/' + box.id
    const link = parent + '/confirm-location'
    window.history.replaceState(null, '', link)
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.get('#local-username').setValue('owner')
    await wrapper.get('#local-password').setValue('fixture password')
    await wrapper.get('.local-login').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[aria-label="Confirmation entry"]').text()).toContain('physically')
    expect(wrapper.find('dialog[open]').exists()).toBe(false)
    const posts = () => f.fetcher.mock.calls.map(([request]) => request as Request).filter(request =>
      request.method === 'POST' && new URL(request.url).pathname === base + '/containers/' + box.id + '/confirmation')
    expect(posts()).toHaveLength(0)
    await wrapper.get('[aria-label="Physical location confirmation"] button').trigger('click')
    await flushPromises()
    expect(wrapper.get('dialog[open]').text()).toContain('Confirm only if you can physically see Box 42')
    expect(window.location.hash).toBe(link)
    expect(posts()).toHaveLength(0)
    await wrapper.get('.local-movement-form form').trigger('submit')
    await flushPromises()
    expect(posts()).toHaveLength(1)
    expect(window.location.hash).toBe(parent)
    wrapper.unmount()
  })

  it('does not bypass confirmation status failure on a direct link', async () => {
    const f = fixture()
    f.signIn()
    f.failConfirmation()
    const parent = '#/groups/' + session.groupId + '/boxes/' + box.id
    window.history.replaceState(null, '', parent + '/confirm-location')
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(wrapper.get('[aria-label="Physical location confirmation"]').text()).toContain('Confirmation status unavailable')
    expect(wrapper.find('dialog[open]').exists()).toBe(false)
    await wrapper.get('[aria-label="Confirmation entry"] button').trigger('click')
    expect(window.location.hash).toBe(parent)
    wrapper.unmount()
  })

  it('reads confirmation without mutation and records a sighting only after explicit submit', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    const status = () => wrapper.get('[aria-label="Physical location confirmation"]')
    expect(status().text()).toContain('Not confirmed at the current location')
    const posts = () => f.fetcher.mock.calls.map(([request]) => request as Request)
      .filter(request => request.method === 'POST' && new URL(request.url).pathname !== base + '/recent-views')
    expect(posts()).toHaveLength(0)
    await status().get('button').trigger('click')
    await flushPromises()
    expect(wrapper.get('dialog[open]').text()).toContain('Confirm only if you can physically see Box 42')
    expect(wrapper.find('[aria-label="Physical location confirmation"]').exists()).toBe(true)
    expect(wrapper.find('#movement-quantity').exists()).toBe(false)
    expect(posts()).toHaveLength(0)
    await wrapper.get('.local-movement-form form').trigger('submit')
    await flushPromises()
    expect(posts()).toHaveLength(1)
    const request = posts()[0]
    expect(new URL(request.url).pathname).toBe(base + '/containers/' + box.id + '/confirmation')
    expect(request.headers.get('If-Match')).toBe('"1"')
    expect(request.headers.get('Idempotency-Key')).toBeTruthy()
    expect(await request.json()).toEqual({ locationId: room.id })
    expect(status().get('time').attributes('datetime')).toBe('2026-12-07T12:00:00Z')
    expect(status().text()).toContain('time recorded by Comb')
    wrapper.unmount()
  })

  it('distinguishes unavailable confirmation data from no sighting', async () => {
    const f = fixture()
    f.signIn()
    f.failConfirmation()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.findAll('.nav-link').find(button => button.text() === 'Pack')!.trigger('click')
    await flushPromises()
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    const status = wrapper.get('[aria-label="Physical location confirmation"]')
    expect(status.text()).toContain('Confirmation status unavailable')
    expect(status.text()).not.toContain('Not confirmed at the current location')
    expect(status.get('button').text()).toBe('Retry status')
    expect(wrapper.get('[aria-label="Selected box details"]').text()).toContain('Camping tote')
    wrapper.unmount()
  })
})
