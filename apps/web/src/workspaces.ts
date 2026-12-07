export const workspaces = [
  { id: 'storage', name: 'Storage', available: true },
  { id: 'pantry', name: 'Pantry', available: false },
  { id: 'belongings', name: 'Belongings', available: false },
  { id: 'crafts', name: 'Crafts', available: false },
  { id: 'make-sell', name: 'Make & Sell', available: false },
  { id: 'garden', name: 'Garden', available: false },
  { id: 'digital', name: 'Digital', available: false },
  { id: 'camping', name: 'Camping/RV', available: false },
] as const
// Registry describes implementation availability, not authorization or user preferences.
