import { describe, expect, it } from 'vitest'
import { parseLocalRoute, localRouteHash, defaultSettingsTab, settingsTabs } from './localRoutes'

const groupId = '018f0000-0000-7000-8000-000000000001'
const id = '018f0000-0000-7000-8000-00000000000a'

describe('local shareable routes', () => {
  it('opens Home from the empty hash, root fragment and exact Home URL only', () => {
    const home = { kind: 'workspace', page: 'home' } as const
    for (const hash of ['', '#/', '#/home']) expect(parseLocalRoute(hash)).toEqual(home)
    expect(localRouteHash(home)).toBe('#/home')
    for (const hash of ['#', '#/Home', '#/home/', '#/home?tab=find', '#/home/scan', '#/home\n', '#//']) expect(parseLocalRoute(hash)).toBeNull()
  })
  it('round trips workspace and exact scoped resource routes', () => {
    for (const page of ['find', 'pack', 'locations', 'items', 'labels', 'settings'] as const) {
      const route = { kind: 'workspace', page } as const
      expect(localRouteHash(route)).toBe('#/' + page)
      expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    }
    for (const resource of ['boxes', 'locations', 'items'] as const) {
      const route = { kind: 'resource', resource, groupId, id } as const
      expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    }
  })
  it('round trips scoped stock view filters and rejects ambiguous filters', () => {
    const route = { kind: 'stock-view', groupId, view: 'all', purpose: 'unassigned', expiresBy: '2027-06-01', q: 'jam %', barcode: '000123', containerId: id, page: 2 } as const
    expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    const prefix = '#/groups/' + groupId + '/stock-view/pantry'
    for (const bad of ['?purpose=sale', '?expiry=unknown&expiresBy=2027-01-01', '?page=0', '?barcode=abc', '?q=a&q=b', '?save=true'])
      expect(parseLocalRoute(prefix + bad)).toBeNull()
  })
  it('round trips item stock filter URLs and rejects ambiguous or unscoped queries', () => {
    const parent = '#/groups/' + groupId + '/items/' + id
    for (const filters of [
      { purpose: 'sale', expiresBy: '2027-03-01', q: 'A12 & %', containerId: id },
      { purpose: 'household', expiry: 'unknown' }, { purpose: 'unassigned' },
      { barcode: '000123' },
    ] as const) {
      const route = { kind: 'resource', groupId, resource: 'items', id, ...filters } as const
      expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    }
    for (const invalid of ['?purpose=other', '?expiry=unknown&expiresBy=2027-03-01', '?q=a&q=b', '?q=+', '?containerId=42',
      '?page=1', '?itemId=' + id, '?save=true', '/history?purpose=sale']) expect(parseLocalRoute(parent + invalid)).toBeNull()
    expect(parseLocalRoute('#/groups/' + groupId + '/boxes/' + id + '?purpose=sale')).toBeNull()
  })
  it('round trips production lists, exact records, revisions and explicit recipe editors', () => {
    for (const route of [
      { kind: 'production', groupId, view: 'recipes' },
      { kind: 'production', groupId, view: 'recipes', operation: 'new' },
      { kind: 'production', groupId, view: 'recipes', recipeId: id },
      { kind: 'production', groupId, view: 'recipes', recipeId: id, operation: 'edit' },
      { kind: 'production', groupId, view: 'recipes', recipeId: id, revision: 2 },
      { kind: 'production', groupId, view: 'events' },
      { kind: 'production', groupId, view: 'events', operation: 'new' },
      { kind: 'production', groupId, view: 'events', operation: 'new', recipeId: id, revision: 2 },
      { kind: 'production', groupId, view: 'events', eventId: id },
      { kind: 'production', groupId, view: 'events', lotId: id },
    ] as const) expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    const root = '#/groups/' + groupId + '/production/'
    for (const bad of ['recipes/new/save', 'recipes/' + id + '/revisions/0', 'recipes/' + id + '/revisions/2147483648',
      'recipes/' + id + '/edit?save=true', 'events/' + id + '/delete', 'events/new/submit', 'events/new?quantity=1', 'events/new/recipes/' + id + '/revisions/0', 'events/new/recipes/' + id + '/revisions/2147483648', 'lots/' + id + '?submit=true'])
      expect(parseLocalRoute(root + bad)).toBeNull()
  })
  it('prefers Household without changing tab order and falls back to the first visible tab', () => {
    expect(settingsTabs).toEqual(['household', 'workspaces', 'scanner'])
    expect(defaultSettingsTab()).toBe('household')
    expect(defaultSettingsTab(['workspaces', 'household', 'scanner'])).toBe('household')
    expect(defaultSettingsTab(['workspaces', 'scanner'])).toBe('workspaces')
    expect(defaultSettingsTab(['scanner', 'workspaces'])).toBe('scanner')
    expect(defaultSettingsTab([])).toBeUndefined()
  })
  it('round trips the scoped Settings list and each working tab only', () => {
    const root = '#/groups/' + groupId + '/settings'
    expect(parseLocalRoute(root)).toEqual({ kind: 'settings', groupId })
    expect(localRouteHash({ kind: 'settings', groupId })).toBe(root)
    for (const tab of ['household', 'workspaces', 'scanner'] as const) {
      const route = { kind: 'settings', groupId, tab } as const
      expect(parseLocalRoute(root + '/' + tab)).toEqual(route)
      expect(localRouteHash(route)).toBe(root + '/' + tab)
    }
    expect(parseLocalRoute(root + '/account')).toEqual({ kind: 'settings', groupId, tab: 'household' })
    for (const suffix of ['/billing', '/administration', '/general', '/pack', '/labels', '/Account', '/scanner/', '/account?save=true'])
      expect(parseLocalRoute(root + suffix)).toBeNull()
  })
  it('round trips scoped warranty policy list, create, detail and edit routes', () => {
    for (const route of [
      { kind: 'warranty-policy', groupId },
      { kind: 'warranty-policy', groupId, operation: 'new' },
      { kind: 'warranty-policy', groupId, policyId: id },
      { kind: 'warranty-policy', groupId, policyId: id, operation: 'edit' },
    ] as const) expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    const parent = '#/groups/' + groupId + '/settings/warranty-policies'
    expect(parseLocalRoute(parent + '/' + id + '/delete')).toBeNull()
    expect(parseLocalRoute(parent + '/new/edit')).toBeNull()
    expect(parseLocalRoute(parent + '/' + id + '?save=true')).toBeNull()
  })
  it('round trips scoped exact barcode lookup and explicit create entry, preserving zeros', () => {
    for (const route of [{ kind: 'barcode', groupId, code: '000123' },
      { kind: 'barcode', groupId, code: '000123', create: true }] as const) {
      expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    }
    const prefix = '#/groups/' + groupId + '/find/barcode/'
    for (const invalid of ['', 'abc', '１２３', '1'.repeat(65), '000123/save', '000123?save=true', '000123\n']) {
      expect(parseLocalRoute(prefix + invalid)).toBeNull()
    }
  })
  it('round trips only allowlisted workflow entry routes with household scope', () => {
    const packing = { kind: 'task', action: 'pack-box', groupId, id } as const
    expect(localRouteHash(packing)).toBe('#/groups/' + groupId + '/boxes/' + id + '/pack')
    expect(parseLocalRoute(localRouteHash(packing))).toEqual(packing)
    for (const action of ['place-box-first', 'place-location-first'] as const) {
      const route = { kind: 'task', action, groupId } as const
      expect(localRouteHash(route)).toBe('#/groups/' + groupId + '/locations/' + action)
      expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    }
    for (const hash of ['#/groups/' + groupId + '/boxes/' + id + '/pack/confirm',
      '#/groups/' + groupId + '/boxes/' + id + '/pack?sessionId=private',
      '#/groups/' + groupId + '/items/' + id + '/pack', '#/locations/place-box-first',
      '#/groups/' + groupId + '/locations/place-location-first/' + id,
      '#/groups/' + groupId + '/boxes/' + id + '/delete']) {
      expect(parseLocalRoute(hash)).toBeNull()
    }
  })
  it('round trips only allowlisted contextual box actions', () => {
    for (const operation of ['edit', 'move', 'confirm-location', 'print-label'] as const) {
      const route = { kind: 'task', action: 'box-action', operation, groupId, id } as const
      expect(localRouteHash(route)).toBe('#/groups/' + groupId + '/boxes/' + id + '/' + operation)
      expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    }
    for (const suffix of ['edit/save', 'move?locationId=' + id, 'confirm-location/submit',
      'print-label?print=true', 'Edit', 'delete']) {
      expect(parseLocalRoute('#/groups/' + groupId + '/boxes/' + id + '/' + suffix)).toBeNull()
    }
  })
  it('round trips only the allowed location and catalogue operations', () => {
    for (const operation of ['edit', 'print-label'] as const) {
      const route = { kind: 'task', action: 'location-action', groupId, id, operation } as const
      expect(localRouteHash(route)).toBe('#/groups/' + groupId + '/locations/' + id + '/' + operation)
      expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    }
    for (const operation of ['edit', 'edit-text'] as const) {
      const route = { kind: 'task', action: 'item-action', groupId, id, operation } as const
      expect(localRouteHash(route)).toBe('#/groups/' + groupId + '/items/' + id + '/' + operation)
      expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    }
    for (const suffix of ['/locations/' + id + '/edit-text', '/items/' + id + '/print-label',
      '/items/' + id + '/edit?name=private', '/locations/' + id + '/move',
      '/items/' + id + '/edit-text/save']) {
      expect(parseLocalRoute('#/groups/' + groupId + suffix)).toBeNull()
    }
  })
  it('round trips exact stock detail identity without accepting arbitrary action parameters', () => {
    const placementId = '018f0000-0000-7000-8000-00000000000b'
    const route = { kind: 'stock', groupId, itemId: id, placementId } as const
    const hash = '#/groups/' + groupId + '/items/' + id + '/stock/' + placementId
    expect(localRouteHash(route)).toBe(hash)
    expect(parseLocalRoute(hash)).toEqual(route)
    for (const operation of ['move', 'asset', 'purchase', 'lot', 'consume'] as const) {
      const action = { ...route, operation }
      expect(localRouteHash(action)).toBe(hash + '/' + operation)
      expect(parseLocalRoute(hash + '/' + operation)).toEqual(action)
    }
    for (const invalid of [hash + '/delete', hash + '?quantity=9', hash + '/',
      hash + '/move/submit', hash + '/consume?quantity=1', hash + '/asset?serial=private', hash + '/purchase?amount=9',
      '#/groups/' + groupId + '/items/' + id + '/stock/42']) {
      expect(parseLocalRoute(invalid)).toBeNull()
    }
  })
  it('round trips scoped creation entries without accepting prefilled values or submission', () => {
    for (const resource of ['boxes', 'locations', 'items'] as const) {
      const route = { kind: 'create', groupId, resource } as const
      const hash = '#/groups/' + groupId + '/' + resource + '/new'
      expect(localRouteHash(route)).toBe(hash)
      expect(parseLocalRoute(hash)).toEqual(route)
      for (const invalid of [hash + '/submit', hash + '?name=private', hash + '?parentId=' + id]) {
        expect(parseLocalRoute(invalid)).toBeNull()
      }
    }
    expect(parseLocalRoute('#/items/new')).toBeNull()
  })
  it('round trips only supported detail sections and scanner entries', () => {
    for (const section of ['details', 'history'] as const) {
      const route = { kind: 'section', groupId, resource: 'items', id, section } as const
      expect(localRouteHash(route)).toBe('#/groups/' + groupId + '/items/' + id + '/' + section)
      expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    }
    const activity = { kind: 'section', groupId, resource: 'boxes', id, section: 'activity' } as const
    expect(parseLocalRoute(localRouteHash(activity))).toEqual(activity)
    expect(localRouteHash(activity)).toBe('#/groups/' + groupId + '/boxes/' + id + '/activity')
    for (const page of ['find', 'pack'] as const) {
      const route = { kind: 'scanner', groupId, page } as const
      expect(localRouteHash(route)).toBe('#/groups/' + groupId + '/' + page + '/scan')
      expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    }
    for (const suffix of ['/items/' + id + '/activity', '/boxes/' + id + '/history',
      '/items/' + id + '/images', '/find/scan?code=private', '/pack/scan/start',
      '/settings/scan']) expect(parseLocalRoute('#/groups/' + groupId + suffix)).toBeNull()
    expect(parseLocalRoute('#/find/scan')).toBeNull()
  })
  it('rejects malformed and unscoped links, arbitrary URLs and secrets', () => {
    for (const hash of ['#/boxes/' + id, '#/groups/' + groupId + '/boxes/42',
      '#/groups/' + groupId + '/boxes/' + id + '?token=secret', '#/find\n',
      '#/find/', '#//external.example', '#/groups/' + groupId + '/boxes/' + id.toUpperCase() + '/edit']) {
      expect(parseLocalRoute(hash)).toBeNull()
    }
  })
})
