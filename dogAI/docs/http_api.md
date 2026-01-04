# HTTP API (Phase 1)

This phase uses **HTTP/JSON** (Python stdlib) to keep dependencies minimal while still enforcing the capability matrix.

All requests must include:

- `X-Module-Id: <module_id>`
- `X-Auth: <token>`

Where `token = "<module_id>:<unix_time_sec>:<hex_hmac_sha256>"`, and the signature is:

`HMAC_SHA256(secret[module_id], "<module_id>|<unix_time_sec>")`

Servers reject requests when:

- module is unknown
- token is invalid or timestamp skew > 60s
- required capability for endpoint is missing

## Data formats

### TraceHeader

```json
{
  "trace_id": "01J...",
  "device_uid": "mic-xyz",
  "host_id": "host-abc",
  "bus_path": { "bus": "USB", "portPath": "1-2.3" },
  "driver": { "name": "wasapi", "version": "..." },
  "fw_version": "n/a",
  "clock": { "domain": "host_monotonic", "sync_mode": "none" },
  "seq": 123,
  "hw_ts_ns": null,
  "host_rx_ts_ns": 1700000000000000000,
  "capture_params": { "sample_rate_hz": 16000, "channels": 1 }
}
```

### Raw record (M0)

POST body for `M0 /v1/raw`:

```json
{ "trace": { "...TraceHeader..." }, "payload_b64": "..." }
```

### Observation (M1)

```json
{
  "obs_id": "01J...",
  "time_ns": 1700000000000000000,
  "type": "audio_energy",
  "measurement": { "rms": 0.02, "dbfs": -34.1, "chunk_ms": 20 },
  "score": 0.9,
  "model_version": "energy_v0",
  "evidence": { "trace_id": "01J..." }
}
```

## M0RawService

- `POST /v1/raw` requires `m0.append_raw`
- `GET /v1/raw/{trace_id}` requires `m0.read_raw`
- `HEAD /v1/raw/{trace_id}` requires `m0.read_raw` (existence check)
- `GET /v1/raw_index?after_seq=<n>` requires `m0.read_index`

## M1ObsService

- `POST /v1/obs` requires `m1.append_obs` and enforces `trace_id` exists in M0
- `GET /v1/obs/{obs_id}` requires `m1.read_obs`
- `GET /v1/obs_index?after_time_ns=<t>` requires `m1.read_obs`

