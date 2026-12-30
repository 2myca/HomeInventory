# UI copy: how Comb talks

Status: approved by the owner when this PR merges (#252).

## 1. Voice

| Do | Don't |
| --- | --- |
| Plain, short, friendly | System speak: "record", "entity", "operation", "request" |
| Sentence case everywhere ("Unit purchase price") | Title Case Labels |
| Name the thing ("Store") | Describe the rule ("Store where this individual unit was purchased") |
| Say it once, where it's needed | Repeat what the screen already shows |
| "You" only when a sentence needs a subject | "Please", "Simply", "Note:" |

Exclamation marks only in celebrations (a box packed, a move finished).

## 2. Words

Use the word on the left. Never show the words on the right.

| Say | Never in the UI |
| --- | --- |
| **Item type** (a specific kind of thing: "USB-C cable, 3 ft") | catalogue, catalogue item, SKU, product record, or "Type" on its own |
| **Item** (things you have; ×N when several) | unit, segment, placement, stock record, record |
| **Supply** (things measured, not counted: flour, screws by weight) | measured stock, quantity contract |
| **Place** | location, location record |
| **Box** | container |
| **Details** | metadata, attributes, custom fields |
| **Batch** | lot |
| **For sale**, **Household** (intended use) | purpose, sale purpose |
| **Barcode** | UPC, EAN, GTIN (except in a barcode setting that needs it) |
| **Label code** (Comb labels) | QR payload, legacy URL, label record |
| **History** | activity, audit log |
| **Workspace** | module |
| **List** | collection |
| **Saved** / **Save** | persisted, committed, submit |

Category is the loose grouping ('Electronics'); an item type belongs to one.

The current UI says 'Item' where it means item type. Batch 14 renames those.

## 3. Labels and hints

1. A label names the field: **Unit purchase price**, **Store**, **Purchased**.
2. No "(optional)". Mark the few required fields with **Required** instead.
3. A hint only when it changes what the person does. One short line under the field: "Prefills new prices. Saved prices keep their own currency."
4. Never explain how the system works ("A recorded location is not a physical sighting").

## 4. Buttons and actions

1. **Verb alone** when the row or card already says what it acts on: **View**, **Move**, **Edit**, **Remove**.
2. **Add a noun only to tell two actions apart** on the same row: **View** beside **Open box**.
3. **Never "here"**. The screen already says where.
4. Accessible names start with the visible word, then add the subject: visible **View**, `aria-label="View USB-C cable in Box 42"` (WCAG 2.5.3, label in name).
5. A dialog's buttons are verbs that match its title: "Remove this box?" → **Remove** / **Cancel**. Never **OK** / **Yes**.

## 5. Status, warnings and empty states

Short fragments, not sentences. No "you", no "yet", no "this place" when the screen gives the context.

| Use | Not |
| --- | --- |
| Cannot undo | You can't undo this. / This action cannot be undone here. |
| No boxes assigned | No boxes in this place yet. / No boxes directly assigned here. |
| Not recorded | No value has been recorded for this field. |
| Saved | Your changes have been saved successfully. |
| Changed elsewhere. Reloaded. | The record was modified by another session. |

Punctuation: a single fragment has no full stop ("Cannot undo"). Two fragments each end with one ("Changed elsewhere. Reloaded.").

## 6. Errors

Say what happened in a few words, then what to do. No codes, HTTP words or stack terms.

| Use | Not |
| --- | --- |
| Couldn't save. Try again. | Request failed (500). |
| Couldn't load details. Retry | Error fetching resource. |
| Not a Comb label. Scan a box or place label. | Legacy URLs, UPCs and other labels are not supported here. |
| Only the owner can change this | Forbidden / 403 |

If the person can't do anything about it, say so plainly and keep the rest of the screen working.

## 7. Numbers, dates and money

- Counts: "3 of 5", "×4", "On 2 of 5".
- Dates: "28 Dec 2027". Relative dates only for the last week ("Yesterday", "3 days ago").
- A relative date always gives the actual date too:
  - **Hover** (pointer): a tooltip shows the actual date, "28 Dec 2027, 14:05".
  - **Tap** (touch): it swaps between the relative and the actual date, and back on the next tap.
  - **Screen readers** hear both: "3 days ago, 26 Dec 2027". Use a `<time datetime="…">` element.
- Money: the currency symbol in the field, the code beside it ("$ 24.99 CAD").
- Units:
  - **Symbols** go straight after the number, no space: "500g", "250ml", "1.5L", "30cm", "2kg", "20°C".
  - **Words** take a space: "2 years", "5 cups", "3 boxes", "1 pair".
  - Use the unit as people say it, singular for 1: "1 year", "1 cup".

## 8. Checklist for every PR that changes copy

1. Words from section 2 only.
2. Buttons: verb alone unless two actions need telling apart; no "here"; accessible name starts with the visible text.
3. Status and empty states as fragments.
4. Errors say what to do next.
5. No "(optional)"; hints only where they change behaviour.
6. Tests that assert copy are updated in the same PR.
