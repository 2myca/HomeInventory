# BoxTrack — Workspaces, Bridges and Integrations

## General rule

Workspaces are **views into the same inventory engine**, not separately owned inventory databases. A location (cabin, RV, locker) is not a workspace unless it needs a distinct workflow. Modules can be enabled/hidden per user or household, while permissions remain server-enforced.

| Workspace | Emphasis | Typical operations |
| --- | --- | --- |
| Storage | Box, shelves, lockers, loose things | Photograph, locate, scan, audit, print |
| Pantry & Food | Lots, quantity, freshness, leftovers | Acquire, cook, consume, give away, spill, spoil |
| Belongings | Durable assets, warranty, lending, resale | Purchase, move, lend, return, list, sell |
| Crafts & Hobbies | Yarn, filament, wood, components | Acquire, consume in project, waste |
| Make & Sell | Products, batches, fair stock | Produce, allocate, sell, return |
| Garden | Seeds, plants, beds, harvest | Plant, care, harvest, give away |
| Camping/RV | Gear, supplies, trip packing | Pack checklist, relocate, maintain |
| Digital | Licences, subscriptions, renewals | Assign seats, renew, cancel |
| Presents | Private ideas through hiding and giving | Plan, order, ship, receive, wrap, gift |

## Typed bridge actions

A bridge rule names input capabilities, allowed outcome, authorization, validation and resulting transaction. It never simply copies a record into another silo.

```mermaid
flowchart LR
  G[Garden harvest] -->|create harvest batch| P[Pantry stock]
  P -->|consume ingredients| M[MealPlanner cooking]
  M -->|produce portions| L[Leftovers stock]
  L -->|reused as ingredient| M
  C[Craft materials] -->|consume + produce| F[Finished goods]
  F -->|allocate stock| S[Make & Sell]
  L -->|eligible prepared food| S
  S -->|sale event| X[Stock reduction]
```

Transfers between rooms/shelves only change physical location. Allocating goods for sale changes reserved/available quantities but does not fabricate new units. Food spoilage, spills, consumption, and gifts to neighbors reduce stock, generally without tracking the recipient. Keep lot/batch tracing, unit conversion and transaction history. Planned meals do not automatically consume ingredients; actual cooking records consumption.

## MealPlanner integration

MealPlanner owns its recipes, cooking guidance, nutrition and planned meals. The BoxTrack/inventory domain owns stock lots, availability, inventory movements and traceability. MealPlanner queries authorized household inventory; completed cooking writes idempotent consumption and production operations. It can produce leftovers, which are independently consumable or reusable in new meals. Cross-app sharing/permissions follow GroundCore's API and consent conventions; never query the other app's DB directly.

## Online barcode providers (#237)

The server asks these when neither the household nor the instance's cache knows a scanned barcode. The browser never does.

| Provider | Address | Limits, as published on 2026-12-29 | Licence |
| --- | --- | --- | --- |
| Open Food Facts | `https://world.openfoodfacts.org` | 15 product reads a minute for each address; it may block an address that goes over | ODbL. Show the `attribution` of the answer with the suggestion |
| UPCitemdb, trial | `https://api.upcitemdb.com` | 100 requests a day and 6 a minute for each address, without a key | Its own terms |

What leaves the server:

- the barcode, in the address of the request
- the fixed list of fields that we want back
- `User-Agent: Comb/0.1.0 (<contact address>)`, which Open Food Facts asks for
- to UPCitemdb only, and only if one is set: our key

For an operator:

| Topic | What to know |
| --- | --- |
| Network | Outbound HTTPS to both addresses. The usual `HTTPS_PROXY` and `NO_PROXY` variables work |
| When it is blocked | Lookups go on with what the household and the cache know. The log has one line about it, at most once an hour |
| `BOXTRACK_LOOKUP_CONTACT_URL` | Optional. An https address where the provider can reach whoever runs this server. Default: this repository. An invalid one stops the start |
| `BOXTRACK_LOOKUP_HOUSEHOLD_LIMIT` | Optional. Online lookups of one household in a minute, 30 by default. For fairness between households |
| `BOXTRACK_UPCITEMDB_KEY` | Optional. The key of a paid UPCitemdb plan. Treat it as a password |
| To turn it off | The household setting `onlineLookup`. It applies to new lookups at once |
| A server that handles one request at a time | An online lookup can hold it for up to 4 seconds. The Mac preview is one |

The limits are counted for the whole server, because both providers count by address. When one is used up, that provider is skipped until there is room again, and the log says so once an hour. The counters are per process: a restart empties them, and several server processes would each allow the full number.

### Is the UPCitemdb trial enough?

For one household on normal days, yes. While packing for a move, the 100 a day can run out. Only a barcode that is new to the household and to the cache counts, but every item that is not food does, because Open Food Facts does not know it. A barcode that UPCitemdb answers with `NOT_FOUND` counts at every scan, because that answer is not stored; see [DECISIONS.md](DECISIONS.md).

| Limit of the trial | Likely to be reached? |
| --- | --- |
| 6 a minute | Rarely. That is a new product every 10 seconds, for a full minute |
| 100 in 24 hours | On a day with more than 100 new barcodes, yes |

When it is reached, New item opens with the barcode and without a name. Nothing is lost, and nothing is stored as "not found".

| | Trial | DEV, with a key | PRO, with a key |
| --- | --- | --- | --- |
| Price, as published on 2026-12-29 | Free | 99 USD a month | 699 USD a month |
| Lookups a day | 100 | 20,000 | 150,000; we use at most 20,000 |
| Short limit | 6 a minute | 15 in 30 seconds | 12 a second; we use at most 15 in 30 seconds |
| Products | The same | The same | The same |

### For a service with many households

**Blocked** until the licences and the scale are settled (owner, 2026-12-29; [DECISIONS.md](DECISIONS.md)). What is published, checked on that day:

| Provider | Way out | To know |
| --- | --- | --- |
| Open Food Facts | Load its nightly export into a table of our own and look there first, and use the API only for products that are newer | No limit, no waiting, and no barcode leaves the server. About 0.9 GB compressed and 9 GB as CSV, of which we need four fields. The project itself recommends this over many API requests |
| UPCitemdb | Its DEV plan: 20,000 lookups a day, 99 USD a month | The key can be set today |

| Licence question | What the published terms say | Still open |
| --- | --- | --- |
| Open Food Facts (ODbL) | Credit it, and share alike: a database made by combining it with others must be open too. The licence makes an exception for a collection of independent databases | Whether our cache, with every answer kept apart under its provider's name, is such a collection. A table for each provider would make that clearer. Ask the project |
| UPCitemdb | Use only "for Customer's operations", not transferable. Nothing about storing answers | Whether answers may be kept for 180 days and shown to other customers of a hosted service. Ask them in writing |

To add a provider, write a `BarcodeProvider` in `barcode_providers.py`, list it in `default_providers`, and add its name to both local OpenAPI files.

## Square and other POS (proposed)

Introduce a provider-neutral Commerce adapter for product mapping, sellable inventory, paid orders/sales, refunds/cancellations, sync reconciliation and craft fair locations. Square can be a first adapter; do not make it core domain. Ensure POS inventory webhooks/orders cannot double-decrement stock; support offline reconciliation. Payments, taxes and merchant compliance remain within the POS/provider where appropriate.

For food sales, provenance, lot tracking, expiry, labeling and local regulatory review may be necessary; a sellable flag alone must not imply eligibility to sell homemade food.

## Configurable modules

Workspace manifests may declare navigation, filters, supported item capabilities, field groups and action IDs. Server owns action schemas, permission checks, stock invariants and atomic transformations. Reject any attempt to embed arbitrary executable code in user-provided manifests.
