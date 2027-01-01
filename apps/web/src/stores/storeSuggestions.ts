import { defineStore } from 'pinia'
import type { InventoryClient } from '../packingQuantity'

// No cache or shared results: each field owns its open list, and the
// session-bound client reads the household's current names each time.
export const useStoreSuggestions = defineStore('storeSuggestions', {
  actions: {
    async suggest(inventory: InventoryClient, q: string, signal: AbortSignal) {
      const { data } = await inventory.storeNames({ q, limit: 8 }, signal)
      return data.map(entry => entry.name)
    },
  },
})
