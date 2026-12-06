# GroundCore 0.7.0 — BoxTrack cloud API (APPS.md Step 2)

This is the **cloud-only** OpenAPI generator. The existing
`spec/boxtrack-openapi.yaml` remains the *development-only* `/api/v1`
contract; Home Assistant's legacy Flask `/api/*` remains unchanged.

GroundCore 0.7.0 rules are taken from
[APPS.md at packages-v0.7.0](https://github.com/2myca/GroundCore/blob/packages-v0.7.0/docs/APPS.md)
and its [tagged spec toolkit](https://github.com/2myca/GroundCore/blob/spec-v0.7.0/spec/README.md).
The toolkit pin is in `spec/requirements.txt`.

## Confirmed choices

- Cloud ownership uses the GroundCore-issued `groupId` UUID. It is not a
  client-supplied authorization claim, and the HA-local `householdId` is not
  reused as a cloud permission.
- Cloud route prefix: `/api/boxtrack/v1`.
- First *specification slice* preserves six **read-only** operations from the
  existing development API: list locations, list containers, get container,
  list container placements, list catalogue entries, search placements.
- Responses use **GroundCore's shared envelope `{data,meta}`**, page
  metadata, Problem Details errors, authentication scheme and Retry-After
  descriptions from the pinned `groundcore_spec` toolkit. This does not
  imply server-side implementation is complete.

## Generating and checking

GroundCore is a **private** repository. A developer with local GitHub read
access to `2myca/GroundCore` can use:

```sh
cd spec
python -m pip install -r requirements.txt
python gen_boxtrack.py
python gen_boxtrack.py --check
python -m unittest discover -s . -p test_cloud_spec.py -v
```

Do not hand-edit `boxtrack-cloud-openapi.yaml`. Only change
`gen_boxtrack.py` and regenerate.

### GitHub Actions credential requirement

GitHub's default HomeInventory workflow token **cannot read a separate
private repository**, even under the same organization. Add a fine-grained
read-only token as the **HomeInventory Actions secret**
`GROUNDCORE_READ_TOKEN`, scoped to **only `2myca/GroundCore`**, with
repository **Contents: Read** access. Do **not** paste the token into a
PR, issue, chat, code, or documentation.

The CI workflow checks out the actual `spec-v0.7.0` GroundCore tag,
installs the toolkit, generates and tests the cloud spec, and commits
**only the generated YAML** on the dedicated Step-2 integration branch.
The PR gate then runs `--check` and ensures the committed generated YAML
matches the toolkit output. Without the secret, CI intentionally fails
closed; it does not copy/maintain GroundCore code inside BoxTrack.

## Security / deployment boundaries

- No HA mode or legacy Flask endpoint is permitted for cloud authentication.
- Browser API calls will go through the GroundCore gateway with its HttpOnly
  session cookie and CSRF protection; BoxTrack does not invent sign-in.
- `groupId` and permissions are validated by GroundCore on the server; an
  input path/parameter never proves group membership.
- This generator **does not** register the app, create a gateway route,
  deploy an API, enable cross-household sharing, connect a private ZIP, or
  authorize cutover.
- Read-only methods preserve the current functional scope. Writes,
  sensitive metadata encryption, events, consent and platform role matrix
  are separate steps after the contract and app registration decisions.

## Next step

After the generated cloud YAML and CI gate are approved, follow tagged
`APPS.md` Step 3, using the platform's `App` schema and
`deploy/apps/README.md` for the registration. Do not infer service
routing or credentials from source implementation.

## Verification completed on 2026-12-04

The owner added `GROUNDCORE_READ_TOKEN`. The tagged toolkit checkout and
cloud spec tests passed on rerun. A branch push generated and committed
`boxtrack-cloud-openapi.yaml` using the exact 0.7.0 toolkit. The PR gate
also checks for stale generated output. Keep the secret for future CI runs.

## GroundCore release coordination

The GroundCore **application packages** have moved to
`packages-v0.7.2` (including the `@2myca` npm scope). The
**spec toolkit is still `groundcore-spec 0.7.0`** at
`spec-v0.7.0`, unchanged by the package release. This generator
must continue to use its pinned `spec/requirements.txt` and
the exact `spec-v0.7.0` checkout until a new spec toolkit is
explicitly tagged.


For cloud contract updates, the explicit `spec-generation/**` branch pattern
uses the existing pinned toolkit workflow to generate and commit YAML on
push. The PR gate independently regenerates and verifies no diff. Do not
hand-edit generated YAML or push generated files directly to main.
