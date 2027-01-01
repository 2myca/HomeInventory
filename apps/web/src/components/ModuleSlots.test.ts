import { mount, flushPromises } from '@vue/test-utils'
import { computed, defineComponent, h, nextTick, ref } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'
import { moduleStates, moduleStatesKey, moduleRoleKey, workspaces, type ModuleRole, type WorkspaceModule } from '../workspaces'
import ModuleItemSlots from './ModuleItemSlots.vue'
import ModuleScanActions from './ModuleScanActions.vue'
import ModuleSettingsGroups from './ModuleSettingsGroups.vue'
import ModuleTeasers from './ModuleTeasers.vue'
import ModuleUpsell from './ModuleUpsell.vue'
import ItemStockFilters from './ItemStockFilters.vue'
import LocalStockView from './LocalStockView.vue'
import AppShell from './AppShell.vue'
import HomeView from './views/HomeView.vue'

const groupId = '018f0000-0000-7000-8000-000000000001'
const preferences = { showUpcoming: true, disabledWorkspaces: [] as string[] }
const session: LocalSession = { accountId: groupId, groupId, username: 'fixture', idleExpiresAt: 0, absoluteExpiresAt: 0 }
const inventory = createLocalApi().forSession(session)
const item: LocalInventory['CatalogueItem'] = { id: groupId, groupId, name: 'Fixture item', category: null, upc: null, version: 1 }
const resolution: LocalInventory['LabelResolution'] = { kind: 'location', location: { id: groupId, groupId, name: 'Fixture place', parentId: null, version: 1 } }
const context = { inventory, stock: null, disabled: false }
function fixture() {
  const itemRun = vi.fn(), scanRun = vi.fn()
  const module: WorkspaceModule = {
    id: 'fixture', name: 'Fixture', available: true, teasers: ['nav', 'item-page'],
    navEntry: { icon: 'items', route: id => ({ kind: 'stock-view', groupId: id, view: 'all' }) },
    homeCard: { icon: 'items', description: 'Fixture card', view: 'all' },
    itemActions: (record, ctx) => [{ id: 'action', label: 'Use ' + record.name, run: () => itemRun(ctx.stock) }],
    itemSections: [{ id: 'section', component: defineComponent({ render: () => h('p', 'Fixture section') }) }],
    scanActions: result => [{ id: 'scan', label: 'Scan ' + result.kind, run: () => scanRun(result) }],
    settingsGroups: [{ id: 'settings', tab: 'workspaces', component: defineComponent({ render: () => h('p', 'Fixture settings') }) }],
  }
  const enabled = ref(true), shown = ref(true), role = ref<ModuleRole>('owner')
  const modules = computed(() => moduleStates({ ...preferences, disabledWorkspaces: shown.value ? [] : ['fixture'] }, [module], () => enabled.value))
  const global = { provide: { [moduleStatesKey as symbol]: modules, [moduleRoleKey as symbol]: role } }
  return { module, global, enabled, shown, role, itemRun, scanRun }
}
describe('module slots', () => {
  it('renders item actions and sections, scan actions and settings only when enabled, even when not shown', async () => {
    const f = fixture()
    const w = mount(defineComponent({ render: () => h('div', [
      h(ModuleItemSlots, { place: 'actions', item, context }),
      h(ModuleItemSlots, { place: 'sections', item, context }),
      h(ModuleScanActions, { resolution }),
      h(ModuleSettingsGroups, { tab: 'workspaces', inventory, groupId }),
      h(ModuleSettingsGroups, { tab: 'scanner', inventory, groupId }),
    ]) }), { global: f.global })
    try {
      expect(w.text()).toContain('Fixture section')
      expect(w.text().match(/Fixture settings/g)).toHaveLength(1)
      await w.get('button').trigger('click')
      expect(f.itemRun).toHaveBeenCalledWith(null)
      await w.findAll('button')[1]!.trigger('click')
      expect(f.scanRun).toHaveBeenCalledWith(resolution)
      f.shown.value = false
      await nextTick()
      expect(w.findAll('button')).toHaveLength(2)
      expect(w.text()).toContain('Fixture section')
      f.enabled.value = false
      await nextTick()
      expect(w.text()).toBe('')
      expect(w.findAll('button')).toHaveLength(0)
    } finally { w.unmount() }
  })

  it('renders a Home card and desktop nav only while shown and enabled', async () => {
    const f = fixture()
    const home = mount(HomeView, { global: f.global, props: { preferences, packingBusy: false, packingError: '',
      boxes: [], locations: [], allLocations: [], items: [], loading: false, unavailable: false } })
    const oldWidth = window.innerWidth
    window.innerWidth = 1200
    const shell = mount(AppShell, { global: f.global, props: { groupId } })
    try {
      expect(home.get('.comb-workspace-shortcut').text()).toContain('Fixture card')
      expect(shell.get('nav').text()).toContain('Fixture')
      f.shown.value = false
      await nextTick()
      expect(home.find('.comb-workspace-shortcut').exists()).toBe(false)
      expect(shell.get('nav').text()).not.toContain('Fixture')
      expect(shell.find('.module-teaser').exists()).toBe(false)
      f.enabled.value = false
      f.shown.value = true
      await nextTick()
      expect(home.find('.comb-workspace-shortcut').exists()).toBe(false)
      expect(shell.get('nav').find('.module-teaser').exists()).toBe(true)
    } finally { home.unmount(); shell.unmount(); window.innerWidth = oldWidth }
  })

  it('shows a nav teaser in the phone More sheet only, and restores focus on close', async () => {
    const f = fixture()
    f.enabled.value = false
    const oldWidth = window.innerWidth
    window.innerWidth = 390
    const w = mount(AppShell, { global: f.global, props: { groupId }, attachTo: document.body })
    try {
      expect(w.find('.module-teaser').exists()).toBe(false)
      const more = w.findAll('button').find(button => button.text() === 'More')!
      more.element.focus()
      await more.trigger('click')
      const teaser = w.get('.module-teaser')
      expect(teaser.attributes('aria-label')).toBe('Fixture is off. Learn how to enable it')
      await teaser.trigger('click')
      await flushPromises()
      const dialog = w.get('.local-modal')
      expect(dialog.attributes('open')).toBeDefined()
      expect(dialog.get('button.local-primary').attributes('disabled')).toBeDefined()
      expect(dialog.text()).toContain('Coming soon')
      expect(dialog.element.contains(document.activeElement)).toBe(true)
      await dialog.trigger('cancel')
      await nextTick()
      expect(w.find('.local-modal').exists()).toBe(false)
      expect(w.get('.comb-sheet').attributes('open')).toBeDefined()
      expect(document.activeElement).toBe(teaser.element)
      await w.get('.comb-sheet-close').trigger('click')
      expect(document.activeElement).toBe(more.element)
    } finally { w.unmount(); window.innerWidth = oldWidth }
  })

  it('renders the item-page teaser and member explanation, not an Enable button; closes with focus restored', async () => {
    const f = fixture()
    f.enabled.value = false
    f.role.value = 'member'
    const w = mount(ModuleTeasers, { global: f.global, props: { place: 'item-page' }, attachTo: document.body })
    try {
      const button = w.get('button')
      expect(button.element.tagName).toBe('BUTTON')
      expect(button.attributes('aria-haspopup')).toBe('dialog')
      await button.trigger('click')
      await flushPromises()
      expect(w.get('dialog').text()).toContain('Ask the household owner')
      expect(w.find('button.local-primary').exists()).toBe(false)
      await w.get('button[aria-label="Close dialog"]').trigger('click')
      expect(document.activeElement).toBe(button.element)
    } finally { w.unmount() }
  })

  it('uses an empty offer slot for an unavailable module regardless of role', async () => {
    const f = fixture()
    const unavailable = { ...f.module, available: false }
    const state = moduleStates(preferences, [unavailable])[0]!
    const w = mount(ModuleUpsell, { props: { state, role: 'owner' } })
    try {
      await flushPromises()
      expect(w.text()).toContain('not available on this installation')
      expect(w.find('button.local-primary').exists()).toBe(false)
      expect(w.text()).not.toContain('Ask the household owner')
      const offered = mount(ModuleUpsell, { props: { state, role: 'member' }, slots: { offer: 'Test offer slot' } })
      try { expect(offered.text()).toContain('Test offer slot') } finally { offered.unmount() }
    } finally { w.unmount() }
  })

  it('uses enabled modules for filter options, pages and production, not shown', async () => {
    const off = ref(false)
    const modules = computed(() => moduleStates({ ...preferences, disabledWorkspaces: ['make-sell'] }, workspaces,
      module => !off.value || module.id !== 'make-sell'))
    const global = { provide: { [moduleStatesKey as symbol]: modules } }
    const filters = mount(ItemStockFilters, { global, props: { filters: {}, boxes: [], boxesLoading: false, boxesError: false } })
    const client = createLocalApi().forSession(session)
    const stock = vi.spyOn(client, 'stockView').mockResolvedValue({ data: [], meta: { page: 1, pageSize: 24, totalCount: 0, requestId: 'fixture' } })
    const view = mount(LocalStockView, { global, props: { inventory: client, locations: [], route: { kind: 'stock-view', groupId, view: 'all' } } })
    try {
      await flushPromises()
      expect(stock).toHaveBeenCalled()
      await filters.get('.item-filter-trigger').trigger('click')
      expect(filters.findAll('option').map(option => option.text())).toContain('For sale')
      expect(view.get('[aria-label="Stock workspace"]').text()).toContain('Make & Sell')
      expect(view.get('[aria-label="Intended use"]').text()).toContain('For sale')
      expect(view.text()).toContain('Production history')
      off.value = true
      await nextTick()
      expect(filters.findAll('option').map(option => option.text())).not.toContain('For sale')
      expect(view.get('[aria-label="Stock workspace"]').text()).not.toContain('Make & Sell')
      expect(view.get('[aria-label="Intended use"]').text()).not.toContain('For sale')
      expect(view.text()).not.toContain('Production history')
    } finally { filters.unmount(); view.unmount() }
  })
})
