import { describe, expect, it } from 'vitest'
import { parseLocalRoute, localRouteHash } from './localRoutes'

const groupId = '018f0000-0000-7000-8000-000000000001'
const id = '018f0000-0000-7000-8000-000000000002'

describe('local shareable routes', () => {
  it('round trips workspace and exact scoped resource routes', () => {
    expect(parseLocalRoute('')).toEqual({ kind: 'workspace', page: 'find' })
    for (const page of ['find', 'pack', 'locations', 'items', 'labels', 'settings'] as const) {
      const route = { kind: 'workspace', page } as const
      expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    }
    for (const resource of ['boxes', 'locations', 'items'] as const) {
      const route = { kind: 'resource', resource, groupId, id } as const
      expect(parseLocalRoute(localRouteHash(route))).toEqual(route)
    }
  })
  it('rejects malformed and unscoped links, arbitrary URLs and secrets', () => {
    for (const hash of ['#/boxes/' + id, '#/groups/' + groupId + '/boxes/42',
      '#/groups/' + groupId + '/boxes/' + id + '?token=secret', '#/find\n',
      '#/find/', '#//external.example', '#/groups/' + groupId + '/boxes/' + id.toUpperCase() + '/edit']) {
      expect(parseLocalRoute(hash)).toBeNull()
    }
  })
})
