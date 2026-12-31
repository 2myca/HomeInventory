/** Authenticated local API; keep the disposable preview api.ts separate.
 * Types are generated from the two local OpenAPI contracts. Browser owns
 * cookies and actual Origin. No bearer tokens, persistence or auto-retry.
 */
import createClient from 'openapi-fetch'
import type { components as Auth, paths as AuthPaths } from './generated/local-auth'
import type { components as Inventory, paths as InventoryPaths } from './generated/local-inventory'

import { requireSuccess, requireLogout, versionHeader, actionKey, trackWrites, type LocalProblem } from './localTransport'
export type LocalSession = Auth['schemas']['Session']
export { LocalApiError, newActionKey, type LocalProblem } from './localTransport'
export type LocalInventory = Inventory['schemas']

export function createLocalApi(fetcher?: typeof fetch) {
  const origin = window.location.origin
  // No caller-supplied origin or cross-origin base. Dedicated HTTPS deployment
  // only; HA ingress path-relative routing needs its own reviewed adapter.
  const options = { credentials: 'same-origin' as const, redirect: 'error' as const,
    cache: 'no-store' as const, ...(fetcher ? { fetch: fetcher } : {}) }
  const auth = createClient<AuthPaths>({ ...options, baseUrl: origin + '/api/local-auth/v1' })
  const inventory = trackWrites(createClient<InventoryPaths>({ ...options, baseUrl: origin + '/api/boxtrack/v1' }))
  // Origin is browser-controlled. Include the actual same-origin value for
  // generated header typing; browser Fetch supplies its own Origin on writes.
  const csrf = { Origin: origin, 'X-CSRF': '1' as const }
  const createHeaders = (key: string) => ({ ...csrf, 'Idempotency-Key': actionKey(key) })
  const editHeaders = (version: number) => ({ ...csrf, 'If-Match': versionHeader(version) })
  const moveHeaders = (version: number, key: string) => ({ ...editHeaders(version), 'Idempotency-Key': actionKey(key) })
  // The opaque token of a group read instead of one record's version.
  const groupHeaders = (token: string, key: string) => ({ ...csrf, 'If-Match': `"${token}"`, 'Idempotency-Key': actionKey(key) })

  return {
    async login(body: Auth['schemas']['Login']) {
      return requireSuccess(await auth.POST('/login', { params: { header: csrf }, body }))
    },
    async session() {
      return requireSuccess(await auth.GET('/session'))
    },
    async logout(all = false) {
      const options = { params: { header: csrf }, body: {} }
      requireLogout(all ? await auth.POST('/logout-all', options) : await auth.POST('/logout', options))
    },
    // Bind inventory calls to the authenticated session's group. The server
    // rechecks membership; the group selector is never authorization itself.
    forSession(session: LocalSession) {
      const groupId = session.groupId
      // Explicit conditional reads despite Cache-Control: no-store. Cache is
      // confined to this authenticated client, keyed by exact resource/page.
      const tags = new Map<string, { etag: string; data: unknown }>()
      async function conditional<T>(key: string, read: (etag?: string) => Promise<{ data?: T; error?: LocalProblem; response: Response }>): Promise<T> {
        const previous = tags.get(key)
        const result = await read(previous?.etag)
        if (result.response.status === 304 && previous) return previous.data as T
        const data = requireSuccess(result)
        const etag = result.response.headers.get('ETag')
        tags.delete(key)
        if (etag) tags.set(key, { etag, data })
        if (tags.size > 128) tags.delete(tags.keys().next().value!)
        return data
      }
      return {
        groupId,
        async undoPackingAddition(additionId: string, body: LocalInventory['PackingUndoInput'], key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/packing-additions/{additionId}/undo', { params: { path: { groupId, additionId }, header: createHeaders(key) }, body }))
        },
        async packingAdditions(sessionId: string, query?: InventoryPaths['/groups/{groupId}/packing-continuation/{sessionId}/additions']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/packing-continuation/{sessionId}/additions', { params: { path: { groupId, sessionId }, query } }))
        },
        async packingContinuation() {
          return requireSuccess(await inventory.GET('/groups/{groupId}/packing-continuation', { params: { path: { groupId } } }))
        },
        async setPackingContinuation(body: LocalInventory['PackingContinuationInput']) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/packing-continuation', { params: { path: { groupId }, header: csrf }, body }))
        },
        // Session POSTs use expectedSessionId CAS, not stock receipt headers.
        async packingSession() {
          return requireSuccess(await inventory.GET('/groups/{groupId}/packing-session', { params: { path: { groupId } } }))
        },
        async openPackingSessionBox(body: LocalInventory['PackingSessionOpenInput']) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/packing-session/boxes', { params: { path: { groupId }, header: csrf }, body }))
        },
        async setPackingSessionActiveBox(body: LocalInventory['PackingSessionActiveInput']) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/packing-session/active', { params: { path: { groupId }, header: csrf }, body }))
        },
        async setPackingSessionArea(body: LocalInventory['PackingSessionAreaInput']) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/packing-session/area', { params: { path: { groupId }, header: csrf }, body }))
        },
        async closePackingSessionBox(containerId: string, body: LocalInventory['PackingSessionCloseInput']) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/packing-session/boxes/{containerId}/close', { params: { path: { groupId, containerId }, header: csrf }, body }))
        },
        async reopenPackingSessionBox(containerId: string, body: LocalInventory['PackingSessionReopenInput']) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/packing-session/boxes/{containerId}/reopen', { params: { path: { groupId, containerId }, header: csrf }, body }))
        },
        async finishPackingSession(body: LocalInventory['PackingSessionFinishInput']) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/packing-session/finish', { params: { path: { groupId }, header: csrf }, body }))
        },
        // Box packing state is its own read, not part of the box record.
        async containerPackingState(containerId: string) {
          return conditional('state:' + containerId, etag => inventory.GET('/groups/{groupId}/containers/{containerId}/packing-state', { params: { path: { groupId, containerId }, header: etag ? { 'If-None-Match': etag } : undefined } }))
        },
        async containerPackingStates(containerId: string[]) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/packing-states', { params: { path: { groupId }, query: { containerId } } }))
        },
        async workspacePreferences() {
          return requireSuccess(await inventory.GET('/groups/{groupId}/workspace-preferences', { params: { path: { groupId } } }))
        },
        async saveWorkspacePreferences(body: LocalInventory['WorkspacePreferences']) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/workspace-preferences', { params: { path: { groupId }, header: csrf }, body }))
        },
        // What is known about a scanned barcode: household first, online providers last (#237).
        // Transport only; the screens follow. It can take about 4 seconds, and it writes nothing.
        async lookUpBarcode(code: string, signal?: AbortSignal) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/barcodes/{code}/lookup', { params: { path: { groupId, code } }, signal }))
        },
        // Household default currency (#251) and online lookup (#237). Transport only; the settings screen follows in #240.
        async householdSettings() {
          return requireSuccess(await inventory.GET('/groups/{groupId}/household-settings', { params: { path: { groupId } } }))
        },
        async updateHouseholdSettings(body: LocalInventory['SetHouseholdSettings'], version: number, key: string) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/household-settings', { params: { path: { groupId }, header: moveHeaders(version, key) }, body }))
        },
        // Every setting with what applies to this account (#274). Transport only; the generated screen follows.
        async settings() {
          return requireSuccess(await inventory.GET('/groups/{groupId}/settings', { params: { path: { groupId } } }))
        },
        // `version` is that of the changed level. The value null resets it.
        async updateSetting(settingKey: LocalInventory['SettingKey'], level: LocalInventory['SettingLevel'], body: LocalInventory['SetSetting'], version: number, key: string) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/settings/{settingKey}/{level}', { params: { path: { groupId, settingKey, level }, header: moveHeaders(version, key) }, body }))
        },
        // Store names this household has used, most used first (#272). Transport only; the Store field follows.
        async storeNames(query?: InventoryPaths['/groups/{groupId}/stores']['get']['parameters']['query'], signal?: AbortSignal) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/stores', { params: { path: { groupId }, query }, signal }))
        },
        async findArtwork() {
          return requireSuccess(await inventory.GET('/groups/{groupId}/find-artwork', { params: { path: { groupId } } }))
        },
        async recentViews() {
          return requireSuccess(await inventory.GET('/groups/{groupId}/recent-views', { params: { path: { groupId } } }))
        },
        async recordRecentView(body: LocalInventory['RecentViewInput']) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/recent-views', { params: { path: { groupId }, header: csrf }, body }))
        },
        async resolveLabel(code: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/labels/resolve', { params: { path: { groupId }, query: { code } } }))
        },
        async locations(query?: InventoryPaths['/groups/{groupId}/locations']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/locations', { params: { path: { groupId }, query } }))
        },
        async customLocationImage(locationId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/locations/{locationId}/custom-image', { params: { path: { groupId, locationId } } }))
        },
        async setCustomLocationImage(locationId: string, body: LocalInventory['CustomLocationImage'], version: number) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/locations/{locationId}/custom-image', { params: { path: { groupId, locationId }, header: editHeaders(version) }, body }))
        },
        async locationGallery(locationId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/locations/{locationId}/gallery', { params: { path: { groupId, locationId } } }))
        },
        async setLocationGallery(locationId: string, body: LocalInventory['LocationGallery'], version: number) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/locations/{locationId}/gallery', { params: { path: { groupId, locationId }, header: editHeaders(version) }, body }))
        },
        async locationContainers(locationId: string, query?: InventoryPaths['/groups/{groupId}/locations/{locationId}/containers']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/locations/{locationId}/containers', { params: { path: { groupId, locationId }, query } }))
        },
        async containers(query?: InventoryPaths['/groups/{groupId}/containers']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/containers', { params: { path: { groupId }, query } }))
        },
        async mediaLibrary(query?: InventoryPaths['/groups/{groupId}/media']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/media', { params: { path: { groupId }, query } }))
        },
        async mediaImage(mediaId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/media/{mediaId}', { params: { path: { groupId, mediaId } } }))
        },
        async mediaGallery(kind: LocalInventory['MediaEntry']['category'], resourceId: string, query?: InventoryPaths['/groups/{groupId}/media-links/{kind}/{resourceId}']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/media-links/{kind}/{resourceId}', { params: { path: { groupId, kind, resourceId }, query } }))
        },
        async changeMedia(kind: LocalInventory['MediaEntry']['category'], resourceId: string, body: LocalInventory['MediaChange'], version: number) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/media-links/{kind}/{resourceId}', { params: { path: { groupId, kind, resourceId }, header: editHeaders(version) }, body }))
        },
        async itemPhotos(itemId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/catalogue-items/{itemId}/photos', { params: { path: { groupId, itemId } } }))
        },
        async setItemPhoto(itemId: string, slot: number, body: LocalInventory['CustomLocationImage'], version: number) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/catalogue-items/{itemId}/photos/{slot}', { params: { path: { groupId, itemId, slot }, header: editHeaders(version) }, body }))
        },
        async itemActivity(itemId: string, query?: InventoryPaths['/groups/{groupId}/catalogue-items/{itemId}/activity']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/catalogue-items/{itemId}/activity', { params: { path: { groupId, itemId }, query } }))
        },
        async placementInformation(placementId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/placements/{placementId}', { params: { path: { groupId, placementId } } }))
        },
        async assetPurchase(placementId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/placements/{placementId}/purchase', { params: { path: { groupId, placementId } } }))
        },
        async setAssetPurchase(placementId: string, body: LocalInventory['SetAssetPurchase'], version: number) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/placements/{placementId}/purchase', { params: { path: { groupId, placementId }, header: editHeaders(version) }, body }))
        },
        async stockView(query: NonNullable<InventoryPaths['/groups/{groupId}/stock']['get']['parameters']['query']> = {}) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/stock', { params: { path: { groupId }, query } }))
        },
        async stockDetails(placementId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/placements/{placementId}/stock-details', { params: { path: { groupId, placementId } } }))
        },
        async updateStockDetails(placementId: string, body: LocalInventory['SetStockDetails'], version: number) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/placements/{placementId}/stock-details', { params: { path: { groupId, placementId }, header: editHeaders(version) }, body }))
        },
        async purchaseWarranty(placementId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/placements/{placementId}/warranty-policy', { params: { path: { groupId, placementId } } }))
        },
        async setPurchaseWarranty(placementId: string, body: LocalInventory['SetPurchaseWarranty'], version: number) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/placements/{placementId}/warranty-policy', { params: { path: { groupId, placementId }, header: editHeaders(version) }, body }))
        },
        async placementAsset(placementId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/placements/{placementId}/asset', { params: { path: { groupId, placementId } } }))
        },
        async setPlacementAsset(placementId: string, body: LocalInventory['SetPlacementAsset'], version: number) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/placements/{placementId}/asset', { params: { path: { groupId, placementId }, header: editHeaders(version) }, body }))
        },
        // Type details, barcodes and Item details (#178 phase 6b). Transport only; screens follow in 6c.
        async typeDetails(itemId: string, query?: InventoryPaths['/groups/{groupId}/catalogue-items/{itemId}/details']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/catalogue-items/{itemId}/details', { params: { path: { groupId, itemId }, query } }))
        },
        async createTypeDetail(itemId: string, body: LocalInventory['CreateTypeDetail'], key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/catalogue-items/{itemId}/details', { params: { path: { groupId, itemId }, header: createHeaders(key) }, body }))
        },
        async updateTypeDetail(itemId: string, definitionId: string, body: LocalInventory['UpdateTypeDetail'], version: number, key: string) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/catalogue-items/{itemId}/details/{definitionId}', { params: { path: { groupId, itemId, definitionId }, header: moveHeaders(version, key) }, body }))
        },
        async typeBarcodes(itemId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/catalogue-items/{itemId}/barcodes', { params: { path: { groupId, itemId } } }))
        },
        async changeTypeBarcodes(itemId: string, body: LocalInventory['ChangeTypeBarcodes'], version: number, key: string) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/catalogue-items/{itemId}/barcodes', { params: { path: { groupId, itemId }, header: moveHeaders(version, key) }, body }))
        },
        async setSegmentDetails(placementId: string, body: LocalInventory['SetSegmentDetails'], version: number, key: string) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/placements/{placementId}/details', { params: { path: { groupId, placementId }, header: moveHeaders(version, key) }, body }))
        },
        // A whole display group (#263). Transport only; the edit sheet follows in part C.
        async groupDetails(placementId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/placements/{placementId}/group-details', { params: { path: { groupId, placementId } } }))
        },
        async setGroupDetails(placementId: string, body: LocalInventory['SetGroupDetails'], token: string, key: string) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/placements/{placementId}/group-details', { params: { path: { groupId, placementId }, header: groupHeaders(token, key) }, body }))
        },
        async undoSegmentDetails(changeId: string, key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/detail-changes/{changeId}/undo', { params: { path: { groupId, changeId }, header: createHeaders(key) }, body: {} }))
        },
        async groupMembers(placementId: string, query?: InventoryPaths['/groups/{groupId}/placements/{placementId}/group-members']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/placements/{placementId}/group-members', { params: { path: { groupId, placementId }, query } }))
        },
        async itemInformation(itemId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/catalogue-items/{itemId}', { params: { path: { groupId, itemId } } }))
        },
        async itemPlacements(itemId: string, query?: InventoryPaths['/groups/{groupId}/catalogue-items/{itemId}/placements']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/catalogue-items/{itemId}/placements', { params: { path: { groupId, itemId }, query } }))
        },
        async productionRecipes(query?: InventoryPaths['/groups/{groupId}/production-recipes']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/production-recipes', { params: { path: { groupId }, query } }))
        },
        async productionRecipe(recipeId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/production-recipes/{recipeId}', { params: { path: { groupId, recipeId } } }))
        },
        async productionRecipeRevisions(recipeId: string, query?: InventoryPaths['/groups/{groupId}/production-recipes/{recipeId}/revisions']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/production-recipes/{recipeId}/revisions', { params: { path: { groupId, recipeId }, query } }))
        },
        async productionRecipeRevision(recipeId: string, revision: number) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/production-recipes/{recipeId}/revisions/{revision}', { params: { path: { groupId, recipeId, revision } } }))
        },
        async createProductionRecipe(body: LocalInventory['SetProductionRecipe'], key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/production-recipes', { params: { path: { groupId }, header: createHeaders(key) }, body }))
        },
        async reviseProductionRecipe(recipeId: string, body: LocalInventory['SetProductionRecipe'], version: number, key: string) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/production-recipes/{recipeId}', { params: { path: { groupId, recipeId }, header: moveHeaders(version, key) }, body }))
        },
        async productionEvents(query?: InventoryPaths['/groups/{groupId}/production-events']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/production-events', { params: { path: { groupId }, query } }))
        },
        async productionEvent(eventId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/production-events/{eventId}', { params: { path: { groupId, eventId } } }))
        },
        async productionProducer(lotId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/stock-lots/{lotId}/producer', { params: { path: { groupId, lotId } } }))
        },
        async completeProduction(body: LocalInventory['CompleteProduction'], key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/production-events', { params: { path: { groupId }, header: createHeaders(key) }, body }))
        },
        async warrantyPolicies(query?: InventoryPaths['/groups/{groupId}/warranty-policies']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/warranty-policies', { params: { path: { groupId }, query } }))
        },
        async warrantyPolicy(policyId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/warranty-policies/{policyId}', { params: { path: { groupId, policyId } } }))
        },
        async createWarrantyPolicy(body: LocalInventory['SetWarrantyPolicy'], key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/warranty-policies', { params: { path: { groupId }, header: createHeaders(key) }, body }))
        },
        async updateWarrantyPolicy(policyId: string, body: LocalInventory['SetWarrantyPolicy'], version: number) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/warranty-policies/{policyId}', { params: { path: { groupId, policyId }, header: editHeaders(version) }, body }))
        },
        async catalogueByBarcode(query: InventoryPaths['/groups/{groupId}/catalogue-items/by-barcode']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/catalogue-items/by-barcode', { params: { path: { groupId }, query } }))
        },
        async stockByBarcode(query: InventoryPaths['/groups/{groupId}/stock/by-barcode']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/stock/by-barcode', { params: { path: { groupId }, query } }))
        },
        async containerStock(containerId: string, query?: InventoryPaths['/groups/{groupId}/containers/{containerId}/stock']['get']['parameters']['query']) {
          return conditional('stock:' + containerId + ':' + JSON.stringify(query ?? {}), etag => inventory.GET('/groups/{groupId}/containers/{containerId}/stock', { params: { path: { groupId, containerId }, query, header: etag ? { 'If-None-Match': etag } : undefined } }))
        },
        async catalogue(query?: InventoryPaths['/groups/{groupId}/catalogue-items']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/catalogue-items', { params: { path: { groupId }, query } }))
        },
        async container(containerId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/containers/{containerId}', { params: { path: { groupId, containerId } } }))
        },
        async placements(containerId: string, query?: InventoryPaths['/groups/{groupId}/containers/{containerId}/placements']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/containers/{containerId}/placements', { params: { path: { groupId, containerId }, query } }))
        },
        async search(query: InventoryPaths['/groups/{groupId}/search']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/search', { params: { path: { groupId }, query } }))
        },
        async createLocation(body: LocalInventory['CreateLocation'], key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/locations', { params: { path: { groupId }, header: createHeaders(key) }, body }))
        },
        async createCatalogueItem(body: LocalInventory['CreateCatalogueItem'], key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/catalogue-items', { params: { path: { groupId }, header: createHeaders(key) }, body }))
        },
        async createContainer(body: LocalInventory['CreateContainer'], key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/containers', { params: { path: { groupId }, header: createHeaders(key) }, body }))
        },
        async updateLocation(locationId: string, body: LocalInventory['UpdateLocation'], version: number) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/locations/{locationId}', { params: { path: { groupId, locationId }, header: editHeaders(version) }, body }))
        },
        async updateItemText(itemId: string, body: LocalInventory['UpdateItemText'], version: number) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/catalogue-items/{itemId}/text', { params: { path: { groupId, itemId }, header: editHeaders(version) }, body }))
        },
        async updateCatalogueItem(itemId: string, body: LocalInventory['UpdateCatalogueItem'], version: number) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/catalogue-items/{itemId}', { params: { path: { groupId, itemId }, header: editHeaders(version) }, body }))
        },
        async updateContainer(containerId: string, body: LocalInventory['UpdateContainerDetails'], version: number) {
          return requireSuccess(await inventory.PATCH('/groups/{groupId}/containers/{containerId}', { params: { path: { groupId, containerId }, header: editHeaders(version) }, body }))
        },
        async pack(containerId: string, body: LocalInventory['CreatePackedPlacement'], key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/containers/{containerId}/placements', { params: { path: { groupId, containerId }, header: createHeaders(key) }, body }))
        },
        async consume(placementId: string, body: LocalInventory['ConsumePlacement'], version: number, key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/placements/{placementId}/consume', { params: { path: { groupId, placementId }, header: moveHeaders(version, key) }, body }))
        },
        async transfer(placementId: string, body: LocalInventory['TransferPlacement'], version: number, key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/placements/{placementId}/transfer', { params: { path: { groupId, placementId }, header: moveHeaders(version, key) }, body }))
        },
        async boxActivity(containerId: string, query?: InventoryPaths['/groups/{groupId}/containers/{containerId}/activity']['get']['parameters']['query']) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/containers/{containerId}/activity', { params: { path: { groupId, containerId }, query } }))
        },
        async confirmation(containerId: string) {
          return requireSuccess(await inventory.GET('/groups/{groupId}/containers/{containerId}/confirmation', { params: { path: { groupId, containerId } } }))
        },
        async confirmLocation(containerId: string, body: LocalInventory['ConfirmContainerLocation'], version: number, key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/containers/{containerId}/confirmation', { params: { path: { groupId, containerId }, header: moveHeaders(version, key) }, body }))
        },
        async relocate(containerId: string, body: LocalInventory['RelocateContainer'], version: number, key: string) {
          return requireSuccess(await inventory.POST('/groups/{groupId}/containers/{containerId}/relocate', { params: { path: { groupId, containerId }, header: moveHeaders(version, key) }, body }))
        },
      }
    },
  }
}
