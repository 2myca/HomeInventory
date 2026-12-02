/** All inventory response models come from spec/boxtrack-openapi.yaml.
 * Run npm run api:generate before typechecking/building.
 * Do not define API response shapes by hand in this frontend.
 */
import createClient from 'openapi-fetch'
import type { components, paths } from './generated/schema'

export type Container = components['schemas']['Container']
export type Location = components['schemas']['Location']
export type CatalogueItem = components['schemas']['CatalogueItem']
export type Placement = components['schemas']['Placement']
export type SearchMatch = components['schemas']['SearchMatch']

const client = createClient<paths>({ baseUrl: '/' })

function unwrap<T>(data: T | undefined, response: Response): T {
  if (!response.ok || data === undefined) {
    if (response.status === 503) {
      throw new Error('The local BoxTrack API is unavailable. Check that it is running on port 5051.')
    }
    if (response.status === 403 || response.status === 401) {
      throw new Error('This development account does not have permission to view inventory.')
    }
    if (response.status === 404) {
      throw new Error('That box was not found or is not available to this household.')
    }
    throw new Error('Inventory could not be loaded. Please try again.')
  }
  return data
}

export async function listContainers(): Promise<Container[]> {
  const { data, response } = await client.GET('/api/v1/containers')
  return unwrap(data, response)
}

export async function listLocations(): Promise<Location[]> {
  const { data, response } = await client.GET('/api/v1/locations')
  return unwrap(data, response)
}

export async function listCatalogue(): Promise<CatalogueItem[]> {
  const { data, response } = await client.GET('/api/v1/catalogue-items')
  return unwrap(data, response)
}

export async function getContainer(containerId: string): Promise<Container> {
  const { data, response } = await client.GET('/api/v1/containers/{containerId}', {
    params: { path: { containerId } },
  })
  return unwrap(data, response)
}

export async function listPlacements(containerId: string): Promise<Placement[]> {
  const { data, response } = await client.GET('/api/v1/containers/{containerId}/placements', {
    params: { path: { containerId } },
  })
  return unwrap(data, response)
}

export async function searchInventory(q: string): Promise<SearchMatch[]> {
  const { data, response } = await client.GET('/api/v1/search', {
    params: { query: { q } },
  })
  return unwrap(data, response)
}
