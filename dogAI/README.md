# dogAI — Traceable, Permissioned Memory Partitions (Phase 1)

Phase 1 implements a single‑modality (microphone) ingestion path with **hard, non-bypassable** constraints:

- `M0` Raw Evidence Store (append‑only): raw audio chunks + `TraceHeader` (hardware path trace)
- `M1` Perception Cache (append‑only): structured `Observation` that must reference an existing `trace_id`
- Capability-based gating at service boundaries (HTTP/JSON, Python stdlib; no external deps)

## Quick start (local, dev)

1) Create dev secrets/capabilities:

```powershell
Copy-Item config\\example.secrets.json config\\secrets.json -Force
Copy-Item config\\example.capabilities.json config\\capabilities.json -Force
```

2) Start services (separate terminals):

```powershell
python -m services.m0_raw_service --port 50051
python -m services.m1_obs_service --port 50052 --m0 http://127.0.0.1:50051
python -m services.m2_world_service --port 50053 --m1 http://127.0.0.1:50052
```

3) Feed `M0` with a WAV-backed DAQ:

```powershell
python -m modules.daq_wav_mic --m0 http://127.0.0.1:50051 --wav .\\assets\\sample.wav
```

4) Run perception to convert `M0` → `M1`:

```powershell
python -m modules.perception_audio_events --m0 http://127.0.0.1:50051 --m1 http://127.0.0.1:50052
```

5) Explain one observation (proof of traceability):

```powershell
python -m tools.explain_obs --m0 http://127.0.0.1:50051 --m1 http://127.0.0.1:50052 --obs <obs_id>
```

## Docs

- Phase‑1 executable instructions: `docs/phase1_commands.md`
- HTTP API and data formats: `docs/http_api.md`
