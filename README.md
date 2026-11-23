# Audiora — IncuBrix Engineering Assessment 1

This candidate submission converts a prompt and duration into original instrumental music. The composer writes four separate parts (drums, bass, harmony, melody), masters their sum, and returns 48 kHz WAV stems, a WAV/MP3 mix, and a rights and measurement manifest. It uses no paid API, stock loops, vocals, or external media samples.

## Architecture

```text
HTTP request → persistent idempotent job record → local symbolic planner → four independent synth stems
             → shared mastering gain → WAV/MP3 output → S3-compatible object storage
             → stable job status and download routes
```

The planner chooses tempo, scale, instrumentation, and note patterns from the prompt and section moods. All sound is synthesized from code-generated waveforms and noise. The engine keeps the source request in the job database and writes outputs separately, so a retry with the same key returns the same job. For a one-stem revision, other stem files remain byte-for-byte unchanged.

## Start and test

1. Install Docker Desktop and start its Linux engine.
2. Run `docker compose up --build -d` in this directory.
3. Check `http://localhost:8000/ready` and `http://localhost:8000/docs`.
4. Run unit, integration and a real S3 end-to-end test with `docker compose exec -T -e E2E_URL=http://127.0.0.1:8000 api python -m pytest -q`.
5. Run the batch client with `python scripts/batch_runner.py examples/request_optimistic.json outputs/batch --base-url http://localhost:8000`.

Audiora at `/music/` includes a fresh-input form for prompt, duration, section plan and loop request. It calls the actual job API and shows newly generated mix, stems and manifest links. Run `python web_preview.py` and open `http://127.0.0.1:8766/music/` to test the browser and API together locally. The production studio at https://incubrix-audiora.vercel.app/music/ is publicly reachable. On Vercel, jobs, idempotency records, narration uploads and audio outputs now use the project's private Vercel Blob store; local and Docker runs retain SQLite and local/S3 storage. A fresh five-second production request returned HTTP 202, then the job lookup and MP3 download returned HTTP 200, and retrying with the same key returned the same ID on 22 November 2026. The Vercel function still completes generation during the POST; this does not yet meet the separate background-worker requirement for requests taking more than two seconds. The older technical demonstration can be started with `python demo_server.py` and opened at `http://127.0.0.1:8766/`; run one server at a time. Its buttons call the actual API and Compose test command. The unedited 23-second technical capture is `submission/ps1_technical_demo.mp4`; the separate unedited 1:11 public-studio walkthrough is `submission/audiora_walkthrough_2026-11-23.mp4`.

The Compose storage service is SeaweedFS, an S3-compatible Apache-licensed object store. Its credentials are clearly dummy values for local testing. Set `S3_ACCESS_KEY` and `S3_SECRET_KEY` privately before exposing any service beyond the computer. All configurable values are listed in `.env.example` and `compose.yaml`.

## API

`POST /api/v1/music/jobs` accepts JSON with `prompt` and `duration_s` (5–300). Optional fields: `sections`, `tempo_bpm`, `key`, `loopable`, `narration_url`, `seed`, and `output`. Send an `Idempotency-Key` header on every POST. A multipart request can use a `narration_file` upload instead of a URL. The response is HTTP 202 with `job_id`, `status`, and `progress`.

`GET /api/v1/jobs/{job_id}` returns job progress, result links, and a structured error when relevant. `GET /health` and `GET /ready` expose liveness and dependency readiness. The OpenAPI 3.1 specification is in `openapi.yaml`.

`POST /api/v1/music/jobs/{job_id}/stems/{stem_name}/regenerate` accepts `{"seed":99}` with a new `Idempotency-Key`. It returns a new job whose other stems are byte-for-byte unchanged.

Error codes: `IDEMPOTENCY_KEY_REQUIRED` (missing header), `IDEMPOTENCY_CONFLICT` (same key, different body), `INVALID_REQUEST` (bad input), `INVALID_STEM`, `JOB_NOT_FOUND`, `FILE_NOT_FOUND`, `INVALID_FILE_PATH`, `UPLOAD_TOO_LARGE`, `SERVICE_RATE_LIMIT`, `GENERATION_FAILED`, `NOT_READY`, and `INTERNAL_ERROR`. Each error has `code`, `message`, `retryable`, and `details`. A generation error is visible in the job status. Invalid section times and unavailable narration produce failed jobs with explicit messages.

Example:

```bash
curl -X POST http://localhost:8000/api/v1/music/jobs \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: example-001" \
  -d '{"prompt":"Warm optimistic acoustic instrumental","duration_s":20,"seed":42}'
```

## Local commands

```bash
python scripts/generate.py examples/request_optimistic.json outputs/example
python scripts/regenerate_stem.py outputs/example bass 99
python scripts/run_core_pack.py outputs/core_pack
python -m pytest -q
```

The batch command writes every request, response, final file and failure in its output directory. The ten varied Core prompts are defined in `scripts/run_core_pack.py`.

## Current limits

- Prompt-to-style interpretation is deterministic and keyword based. Unusual or non-English prompts can be interpreted poorly; the manifest warns when non-English text is detected.
- Output is mono. It meets the sample-rate contract but is not a finished stereo production mix.
- The instrument voices are original synthetic sounds. Thirteen friends reported listening results on 23 November 2026; four comments require audio follow-up. See `LISTENING_PROTOCOL.md`.
- Local electricity and hardware depreciation have not been measured; external API/media spend is zero.
- Public live generation and cross-deployment Blob persistence have been checked. A separate background worker for requests over two seconds remains unimplemented.

See `REPORT.md` for measured results and trade-offs, `SOURCES.md` for licensing, and `AI_USE.md` for development assistance disclosure.

`LISTENING_PROTOCOL.md` records the candidate-supplied results of a completed friend review for the ten Core prompts, sections, endings and loop. Playback setups were not supplied, and four specific observations need follow-up before marking every quality requirement met.

The updated audio test pack is in the private repository's [evidence release](https://github.com/BRGOVIND/incubrix-ps1-music-assessment/releases/tag/evidence-v1): `core_pack_v2.tar.gz` (ten prompts) and `hard_cases_v2.tar.gz` (eight cases, including expected failures). The earlier archives remain there for comparison. Each case has its input and manifest/result. The release requires repository reviewer access.
