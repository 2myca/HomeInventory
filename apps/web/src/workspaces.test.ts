import { describe, expect, it } from 'vitest'
import { enabledModules, moduleStates, moduleTeasers, productionLinks, purposeLabel, rowMarkers, shownModules,
  stockPages, useFilterValues, workspaces, workspaceRouteEnabled, type WorkspaceModule } from './workspaces'

const preferences = { showUpcoming: true, disabledWorkspaces: [] }
const state = (off: string[] = [], hidden: string[] = []) => moduleStates(
  { ...preferences, disabledWorkspaces: hidden }, workspaces, module => !off.includes(module.id))
const groupId = '018f0000-0000-7000-8000-000000000001'

describe('workspace modules', () => {
  it('keeps Storage always on and shown, even with contradictory inputs', () => {
    const storage: WorkspaceModule = { id: 'storage', name: 'Storage', available: false, teasers: ['nav', 'item-page'] }
    const states = moduleStates({ ...preferences, disabledWorkspaces: ['storage'] }, [storage], () => false)
    expect(states[0]).toMatchObject({ available: true, enabled: true, shown: true })
    expect(moduleTeasers(states, 'nav')).toEqual([])
    expect(moduleTeasers(states, 'item-page')).toEqual([])
  })
  it('preserves availability, enabled and personal visibility as separate switches', () => {
    expect(state().filter(s => s.enabled).map(s => s.module.id)).toEqual(['storage', 'pantry', 'make-sell'])
    expect(moduleStates(preferences, workspaces, () => true).find(s => s.module.id === 'crafts')).toMatchObject({ available: false, enabled: false, shown: true })
    expect(state(['pantry']).find(s => s.module.id === 'pantry')).toMatchObject({ available: true, enabled: false, shown: true })
    expect(state([], ['make-sell']).find(s => s.module.id === 'make-sell')).toMatchObject({ enabled: true, shown: false })
    expect(shownModules(state([], ['make-sell'])).map(m => m.id)).toEqual(['storage', 'pantry'])
    expect(enabledModules(state([], ['make-sell'])).map(m => m.id)).toContain('make-sell')
    expect(shownModules(moduleStates(null)).map(m => m.id)).toEqual(['storage'])
    expect(moduleStates({ showUpcoming: false, disabledWorkspaces: [] }).find(s => s.module.id === 'crafts')?.shown).toBe(false)
  })
  it('never renders teasers in M1; only explicitly designated modules are eligible', () => {
    for (const place of ['nav', 'item-page'] as const) expect(moduleTeasers(moduleStates(preferences), place)).toEqual([])
    const fixture: WorkspaceModule = { id: 'fixture', name: 'Fixture', available: true, teasers: ['item-page'] }
    const states = moduleStates(preferences, [fixture], () => false)
    expect(moduleTeasers(states, 'nav')).toEqual([])
    expect(moduleTeasers(states, 'item-page').map(s => s.module.id)).toEqual(['fixture'])
    expect(moduleTeasers(moduleStates(preferences, [fixture]), 'item-page')).toEqual([])
  })
  it('retains existing marker order, mixed quantities and exact labels; shown does not change them', () => {
    const row = { byPurpose: { sale: 2, household: 3, unassigned: 1 } }
    const expected = [{ key: 'sale', label: 'For sale · 2' }, { key: 'household', label: 'Household · 3' }, { key: 'unassigned', label: 'Unassigned · 1' }]
    expect(rowMarkers(state(), row)).toEqual(expected)
    expect(rowMarkers(state([], ['make-sell', 'pantry']), row)).toEqual(expected)
    expect(rowMarkers(state(['make-sell']), row)).toEqual(expected.slice(1))
    expect(rowMarkers(state(), { purpose: 'sale' })).toEqual([{ key: 'sale', label: 'For sale' }])
    expect(rowMarkers(state(['make-sell']), { purpose: 'sale' })).toEqual([])
    expect(rowMarkers(state(), { purpose: null })).toEqual([])
    expect(rowMarkers(state(), { byPurpose: { sale: 0, household: 0, unassigned: 2 } })).toEqual([])
    expect(purposeLabel(state(), 'household')).toBe('Household use')
    expect(purposeLabel(state(['pantry']), 'household')).toBeUndefined()
  })
  it('slots filter values, stock routes and production independently of shown', () => {
    expect(useFilterValues(state([], ['pantry', 'make-sell'])).map(v => v.value)).toEqual(['household', 'sale', 'unassigned'])
    expect(useFilterValues(state(['make-sell'])).map(v => v.value)).toEqual(['household', 'unassigned'])
    expect(stockPages(state(['pantry'])).map(({ page }) => page.view)).toEqual(['all', 'make-sell'])
    expect(productionLinks(state([], ['make-sell'])).map(link => link.value)).toEqual(['recipes', 'events'])
    expect(productionLinks(state(['make-sell']))).toEqual([])
    expect(workspaceRouteEnabled(state(['make-sell']), { kind: 'production', view: 'recipes', groupId })).toBe(false)
    expect(workspaceRouteEnabled(state([], ['make-sell']), { kind: 'stock-view', view: 'make-sell', groupId })).toBe(true)
    expect(workspaceRouteEnabled(state(['make-sell']), { kind: 'stock-view', view: 'make-sell', groupId })).toBe(false)
    expect(workspaceRouteEnabled(state(['make-sell']), { kind: 'stock-view', view: 'all', groupId, purpose: 'sale' })).toBe(false)
    expect(workspaceRouteEnabled(state(['make-sell']), { kind: 'stock-view', view: 'all', groupId })).toBe(true)
  })
})
