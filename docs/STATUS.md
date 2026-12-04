# BoxTrack — Status

Updated 2026-12-04. **GroundCore 0.7.0 authentication-mode safety checkpoint.**

GroundCore integration follows the tagged `packages-v0.7.0` APPS.md in order. Toolkit tag `spec-v0.7.0` is pinned in `spec/requirements.txt`. The existing cloud/dev API and handwritten draft API spec are **not yet** a production GroundCore implementation; the next required operation is a toolkit-generated app spec.

## Home Assistant compatibility / security

HA add-on version **3.6.9** adds `groundcore_authentication_disabled` (default `true`) and `groundcore_origin` (currently inert). The single-user HA mode continues to use its existing local MariaDB and UI; there is no multi-household sharing in that mode.

When the option is `false`, this version stops before DB init, synchronization or web-server startup: **real GroundCore gateway sign-in is not integrated yet**. The unauthenticated Flask server itself checks the explicit HA-local mode environment and will refuse to start in cloud/other modes. There is **no fallback** to HA access if GroundCore cannot be reached. Cloud household records are never exposed by local HA mode.

See [GROUNDCORE-INTEGRATION.md](GROUNDCORE-INTEGRATION.md) for the pinned GroundCore package contracts, mode isolation, planned gateway flow and outstanding requirements.

## Migration status

The latest verified offline full HA ZIP contains **2,765 preserved records**, **26 rooms, 17 boxes, 2,567 catalogue items, 47 placements, 2 photos** and private structures. Original HA remains authoritative. PostgreSQL import remains a staging proof, not active cloud data; no source archive uploaded or cutover authorized.

## Next

In APPS.md order: produce generated BoxTrack API spec, then app registration and token-audience gateway route, then deploy/service initialization, platform events and contract testing. Do not promise a working GroundCore login until the gateway and protected domain API are actually available and independently verified.
