---
name: series-pipeline
description: Run a recurring video series (daily/weekly episodes with fixed hosts, format and visual identity) as a pipeline: topic pool, per-episode checklist, continuity locks, publish rhythm. Use for faceless channels and serialized short-form shows.
---

# Series Pipeline

A series is not N independent videos. It is one format, repeated with variation.

## Lock the format once
- Hosts/characters, opening and closing beats, title-card and subtitle style, BGM identity, runtime band, publish time.
- Write these into a format sheet; every episode is checked against it (`episode-qa`).

## Per episode
1. Pick from a maintained topic pool (never start from a blank page on publish day).
2. Script -> review pass by a second pair of eyes/model -> revise -> final read.
3. Generate visuals from the shot list; narration as one continuous performance, not sentence-by-sentence stitching (stitched TTS kills natural pauses).
4. Assemble, run `episode-qa`, publish at the locked time, log performance notes into the topic pool.

## Continuity rules
- Alternate what the format says to alternate (e.g. which host opens); keep everything else boringly identical.
- A format change is a deliberate, logged decision — never drift.
- Keep a per-episode archive: script, shot list, final cut, publish link, metrics snapshot.
