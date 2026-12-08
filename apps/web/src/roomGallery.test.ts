import { describe, expect, it } from 'vitest'
import { rankedRoomGallery, roomGallery } from './roomGallery'

describe('room gallery relevance', () => {
  it('prioritizes exact and partial garage names without removing other options', () => {
    expect(rankedRoomGallery('Garage')[0].id).toBe('garage')
    expect(rankedRoomGallery('Garage shelf')[0].id).toBe('garage')
    expect(rankedRoomGallery('Garage')).toHaveLength(roomGallery.length)
  })
  it('prioritizes bedroom variants and exact primary bedroom', () => {
    expect(rankedRoomGallery('Bedroom').slice(0, 4).every(row => row.id.includes('bedroom'))).toBe(true)
    expect(rankedRoomGallery('Primary bedroom')[0].id).toBe('primary-bedroom')
    expect(rankedRoomGallery('Unknown')).toEqual(roomGallery)
  })
})
