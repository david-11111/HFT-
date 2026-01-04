# Phase 1 — Single‑modality perception (Microphone) framework adaptation

Each instruction includes: Goal / Preconditions / Steps / Verification.

## Instruction 1 — Stand up M0/M1 service skeleton

**Goal**
- Run two isolated processes: `M0RawService` and `M1ObsService`, reachable via HTTP.

**Preconditions**
- Python 3.12+

**Steps**
1) Create dev configs:
   - `config/example.secrets.json` → `config/secrets.json`
   - `config/example.capabilities.json` → `config/capabilities.json`
   - If you already have existing files, merge in the new module ids (`m2_world`, `estimator`) and capabilities.
2) Start services:
   - `python -m services.m0_raw_service --port 50051`
   - `python -m services.m1_obs_service --port 50052 --m0 http://127.0.0.1:50051`
   - `python -m services.m2_world_service --port 50053 --m1 http://127.0.0.1:50052`

**Verification**
- `GET /healthz` returns `200` on both services.

## Instruction 2 — Enforce capability checks at the boundary

**Goal**
- Every endpoint is gated by required capabilities; no direct in-process bypass exists.

**Preconditions**
- `config/secrets.json` and `config/capabilities.json` exist

**Steps**
1) Use `common/authz.py` in every request handler to:
   - authenticate `X-Module-Id` + `X-Auth`
   - authorize required capability per endpoint

**Verification**
- Call `POST /v1/raw` with `X-Module-Id: perception` must return `403`.

## Instruction 3 — DAQ microphone (WAV-backed) to M0 with TraceHeader

**Goal**
- Feed `M0` with raw audio chunks and complete `TraceHeader`.

**Preconditions**
- Provide a WAV file path via `--wav` (16-bit PCM recommended)

**Steps**
1) Run:
   - `python -m modules.daq_wav_mic --m0 http://127.0.0.1:50051 --wav assets/sample.wav`
2) The module:
   - reads WAV in fixed chunks (default 20ms)
   - generates `trace_id` + `seq` + `host_rx_ts_ns`
   - appends to `M0 /v1/raw`

**Verification**
- `GET /v1/raw_index` shows increasing `seq` and `trace_id` entries.

## Instruction 4 — Perception reads M0 and writes M1 observations

**Goal**
- Convert raw audio chunks into structured `Observation`s in `M1`.

**Preconditions**
- `M0` has data (`Instruction 3` running)

**Steps**
1) Run:
   - `python -m modules.perception_audio_events --m0 http://127.0.0.1:50051 --m1 http://127.0.0.1:50052`
2) The module:
   - polls `M0 /v1/raw_index` for new chunks
   - fetches raw chunk from `M0 /v1/raw/{trace_id}`
   - computes RMS energy and emits `Observation(type=audio_energy)` to `M1 /v1/obs`

**Verification**
- `GET /v1/obs_index` returns `audio_energy` observations whose `evidence.trace_id` exists in `M0`.

## Instruction 5 — Reference integrity checks (M1 write gate)

**Goal**
- M1 refuses any observation that cannot be traced to a real `trace_id` in M0.

**Preconditions**
- `M1` has connectivity to `M0` (configured via `--m0`)

**Steps**
1) In `M1 /v1/obs` handler, reject when:
   - `evidence.trace_id` missing
   - `trace_id` not found in `M0` (HEAD check)

**Verification**
- Submit an observation with a fake `trace_id` returns `412 Precondition Failed`.

## Instruction 6 — Minimal Explain tool (Trace chain proof)

**Goal**
- Given `obs_id`, return `Observation + TraceHeader` for debugging/audit.

**Preconditions**
- Observations exist (`Instruction 4`)

**Steps**
1) Run:
   - `python -m tools.explain_obs --m0 http://127.0.0.1:50051 --m1 http://127.0.0.1:50052 --obs <obs_id>`

**Verification**
- Output includes `TraceHeader.device_uid/bus_path/seq/host_rx_ts_ns` and matches the observation’s `evidence.trace_id`.

## (Optional) Instruction 7 — Commit a minimal physical entity to M2

**Goal**
- Prove the next hop of the chain: `M1 obs_id → M2 commit(update)` with evidence integrity and path whitelist.

**Preconditions**
- `M2` service is running
- Observations exist (`Instruction 4`)

**Steps**
1) Run:
   - `python -m modules.estimator_stub --m1 http://127.0.0.1:50052 --m2 http://127.0.0.1:50053`

**Verification**
- `GET /v1/snapshot/latest` from M2 (audit identity) includes entity `sound_source_1`.
