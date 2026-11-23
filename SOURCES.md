# Sources, tools and licences

| Component | Use | Licence / evidence |
|---|---|---|
| Original candidate Python source | Prompt planning, symbolic composition, synthesis, job service | Candidate-authored; no pre-existing songs or sample loops |
| Python | Runtime | Python Software Foundation Licence — https://docs.python.org/3/license.html |
| NumPy | Numeric synthesis | BSD-3-Clause — https://github.com/numpy/numpy/blob/main/LICENSE.txt |
| SciPy | Test WAV inspection and DSP tools | BSD-3-Clause — https://github.com/scipy/scipy/blob/main/LICENSE.txt |
| FastAPI | HTTP API | MIT — https://github.com/fastapi/fastapi/blob/master/LICENSE |
| Pydantic | Request models | MIT — https://github.com/pydantic/pydantic/blob/main/LICENSE |
| HTTPX | Batch client and API tests | BSD-3-Clause — https://github.com/encode/httpx/blob/master/LICENSE.md |
| boto3 | S3-compatible output client | Apache-2.0 — https://github.com/boto/boto3/blob/develop/LICENSE |
| PyYAML | OpenAPI export | MIT — https://github.com/yaml/pyyaml/blob/main/LICENSE |
| FFmpeg | WAV/MP3 conversion and loudness measurement | Debian container build 7.1.5 declares GPL v2 or later (`docker compose exec api ffmpeg -L`); https://ffmpeg.org/legal.html . The service invokes the executable as a separate process; redistributors must comply with the build's licence. |
| SeaweedFS | Local S3-compatible storage in Compose | Apache-2.0 — https://github.com/seaweedfs/seaweedfs/blob/master/LICENSE |
| Inter and Lobster fonts | Website interface only | SIL Open Font License 1.1; licence files are included in `public/assets/` |
| Candidate-supplied intro photos and short background videos | Website decoration only; not used to generate music | Files in `public/assets/intro/`; original source and commercial reuse rights were not documented in this hand-in and require candidate confirmation before production reuse |
| OpenAI Codex | Development assistance | Disclosed in `AI_USE.md`; not called by the runtime |

No stock music, loops, SoundFonts, voices, or external media assets are used in the music-generation path. The website uses the separately disclosed decorative media above. The SeaweedFS image is pinned by digest in `compose.yaml`.
