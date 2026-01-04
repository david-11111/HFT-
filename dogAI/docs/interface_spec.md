# Interface-level spec (enforceable)

All services are **separate processes**. The only supported access path is via HTTP APIs described below.

Every request (except `/healthz`) must include:

- `X-Module-Id: <module_id>`
- `X-Auth: <token>`

Token format and verification: `docs/http_api.md`.

## Capabilities

Capability strings are the only authorization primitive. Modules are assigned capabilities in `config/capabilities.json`.

### Phase 1
- `m0.append_raw`, `m0.read_raw`, `m0.read_index`
- `m1.append_obs`, `m1.read_obs`

### Phase 2 (M2)
- `m2.commit_update`, `m2.read_snapshot`

## M0RawService (`services/m0_raw_service.py`)

- `GET /healthz` no auth
- `POST /v1/raw` requires `m0.append_raw`
- `GET /v1/raw/{trace_id}` requires `m0.read_raw`
- `HEAD /v1/raw/{trace_id}` requires `m0.read_raw`
- `GET /v1/raw_index?after_seq=<n>` requires `m0.read_index`

## M1ObsService (`services/m1_obs_service.py`)

- `GET /healthz` no auth
- `POST /v1/obs` requires `m1.append_obs`
  - hard gate: `evidence.trace_id` must exist in M0, otherwise `412`
- `GET /v1/obs/{obs_id}` requires `m1.read_obs`
- `GET /v1/obs_index?after_time_ns=<t>` requires `m1.read_obs`

## M2WorldService (`services/m2_world_service.py`)

- `GET /healthz` no auth
- `POST /v1/commit` requires `m2.commit_update`
  - hard gate: `evidence_ptrs` must be non-empty and every `obs_id` must exist in M1, otherwise `412`
  - hard gate: all `entity_deltas[*].set` paths must be in the M2 whitelist, otherwise `400`
  - MVCC: `base_version` must match current `version`, otherwise `409`
- `GET /v1/snapshot/latest` requires `m2.read_snapshot`
- `GET /v1/snapshot/{version}` requires `m2.read_snapshot`

