import { mount } from '@vue/test-utils'
import { h } from 'vue'
import { describe, expect, it } from 'vitest'
import CombBee from './CombBee.vue'

describe('CombBee', () => {
  it('is decorative, scales to the requested size and uses separate clip paths', () => {
    const wrapper = mount({ render: () => h('div', [h(CombBee, { size: 60 }), h(CombBee)]) })
    try {
      const bees = wrapper.findAll('svg')
      expect(bees.map(bee => bee.attributes('width'))).toEqual(['60', '120'])
      expect(bees.map(bee => bee.attributes('height'))).toEqual(['50', '100'])
      const ids = bees.map(bee => bee.get('clipPath').attributes('id'))
      expect(new Set(ids).size).toBe(2)
      for (const [index, bee] of bees.entries()) {
        expect(bee.attributes('aria-hidden')).toBe('true')
        expect(bee.attributes('focusable')).toBe('false')
        expect(bee.get('g').attributes('clip-path')).toBe('url(#' + ids[index] + ')')
      }
    } finally { wrapper.unmount() }
  })
})
