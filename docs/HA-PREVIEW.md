# Early Home Assistant feedback milestone (proposal, 2026-12-06)

The owner wants to try visible interface/features on the existing HA
instance before the full modern replacement is ready. Continue the
current implementation order but target an opt-in preview, not a big-bang
cutover or waiting for GroundCore/native apps/all modes.

1. Typed local API and auth contract (PR #54 merged, CI green).
2. Modern Vue sign-in/session shell (current candidate), find/list/detail screens
   using authenticated API, pagination, and visible error/session states.
   Then create/edit/pack/transfer/relocate forms in reviewable increments.
3. Isolated HA preview add-on (proposed separate slug/Ingress panel;
   investigate HA build context and supported architectures). Synthetic
   disposable inventory and credentials, isolated volumes/databases,
   no real-data import, no shared legacy DB writes, no direct published
   port, opt-in installation, clearly marked preview. Verify actual
   Supervisor ingress peer/user mapping, cookie/path/CSRF trust boundary
   and correct identity/permission checks; explicitly provision access.
   Build/test on disposable Docker first; only owner installs on HA.
   A separate add-on within the same HA instance is not a second HA.
4. Owner feedback on real devices, usability/bugs; evolve preview in
   small releases. Only after full archive/media/number migration,
   read-back/rollback and permission review may real inventory be used
   or the existing add-on replaced; owner explicitly approves.

No version bump, installable preview image or deployment in this slice.
Timing is milestone-based, not a calendar promise. Initial preview may
be read-only while mutations and migration are reviewed. Keep the
legacy 3.6.9 add-on working; don't rely on the insecure disposable
Mac stub for network-exposed preview. The exact packaging and ingress
choice remain subject to review.

The separate authenticated build now exists in the candidate PR. It is
not an installable add-on: its API requires a dedicated HTTPS origin
and the HA ingress path/provider has not yet been implemented. Keep the
preview synthetic and opt-in; the next UI slice adds create/edit forms.

Container create/edit UI is the current candidate. Location/catalogue
management and packing/movement follow. A synthetic read/write preview
still needs an isolated runtime and verified HA Ingress; no installable
add-on or version bump in this change.

Location/catalogue management is the current candidate; packing and
movement UI is next. The isolated synthetic HA preview remains the first
hands-on milestone, not a production migration. Actual ingress trust
and packaging are still required.

## Mac feedback milestone takes priority

Owner requested a notification/instructions when the modern app is ready
for local Mac testing. After movement UI, implement a dedicated single
startup command for loopback HTTPS, actual local auth/inventory API,
separate MariaDB schemas and synthetic fixtures. Keep existing preview
and HA data untouched. Verify repeatable real-stack startup and persistence
before calling it ready. Then continue HA preview packaging and ingress
review. No deployment or install command yet in the movement candidate.

## Mac runtime candidate

PR #58 merged with frontend CI green. Separate synthetic runtime and
single-command startup are the current candidate; [MODERN-MAC.md](MODERN-MAC.md)
contains the exact proposed steps and readiness gate. Require real-stack
CI on both container architectures before requesting owner testing. Mac
feedback precedes further HA packaging. No real-data or HA connection.

## 2026-12-07 Mac feedback milestone achieved

Owner successfully ran the modern Mac app. See MODERN-MAC.md for
observed issues and recovery, UI-DESIGN.md for remaining design gap.
Functional progression approved despite interim styling. Continue local
confirmation and scan/label workflow; HA opt-in synthetic preview still
requires separate packaging and Ingress trust/identity review. No actual
HA preview or migration completed.
