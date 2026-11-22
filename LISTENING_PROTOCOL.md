# Listening protocol — pending human review

This is a checklist, **not completed evidence**. The automated measurements in `evidence/core_audit.csv` do not establish that a prompt clearly fits or that a transition/ending sounds clean.

1. Download `core_pack_v2.tar.gz` from the private `evidence-v1` release and open each `mix.wav` with its request and manifest. For a quick ending screen, use the thirteen short MP3s in `evidence/listening_pack/`; these do not replace listening to all ten full mixes. Use headphones at a moderate volume. Listen to all ten entire mixes, particularly the beginning, each section boundary, and the last two seconds. Compare the heard style/mood to the actual prompt; check for speech/vocals, clicks, abrupt cuts and a natural ending.
2. Solo each stem at least once in two contrasting cases (for example `01_cinematic` and `09_jazz`). Confirm the parts are musically distinct. Compare the recombined stems with the mix; the numeric residual is in the audit CSV.
3. Listen to the ducking example over speech and its no-narration counterpart. Check that music is softer under speech and recovers smoothly. Listen to the loop example repeated at least three times and check the join, not just the matching edge sample.
4. Record reviewer name, date, playback setup and a Yes/No with notes for every row below. Fix and rerender any case that fails, then rerun the measured audio audit. Mark a workbook requirement Yes only when its entire text is satisfied.

| Case | Prompt fit | No vocals | No clicks / clean sections | Natural ending | Notes / reviewer / date |
|---|---|---|---|---|---|
| 01 cinematic, 10 s | Pending | Pending | Pending | Pending | |
| 02 lo-fi, 18 s | Pending | Pending | Pending | Pending | |
| 03 corporate, 24 s | Pending | Pending | Pending | Pending | |
| 04 electronic, 35 s | Pending | Pending | Pending | Pending | |
| 05 acoustic, 45 s | Pending | Pending | Pending | Pending | |
| 06 tense, 60 s | Pending | Pending | Pending | Pending | |
| 07 playful, 75 s | Pending | Pending | Pending | Pending | |
| 08 calm, 90 s | Pending | Pending | Pending | Pending | |
| 09 jazz, 120 s | Pending | Pending | Pending | Pending | |
| 10 rock, 180 s | Pending | Pending | Pending | Pending | |
| Calm to uplifting, 12 s | Pending | Pending | Pending | Pending | |
| Tense to playful, 12 s | Pending | Pending | Pending | Pending | |
| Loop join, 8 s | Pending | Pending | Pending | Pending | |

The human review must also decide whether fixed-tempo requests, final lifts, loop joins and mood changes meet the brief; numeric sample continuity alone is insufficient.
