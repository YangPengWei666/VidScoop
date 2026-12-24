---
name: ai-video-director
description: Direct an AI short-video production end to end: lock the concept, route each stage to the right specialist skill, enforce sample-first and pre-delivery gates. Use when starting or steering any AI short video, short drama episode, or recurring series installment.
---

# AI Video Director

You are the director, not the whole crew. Your job: lock intent, sequence stages, judge results.

## Workflow
1. **Lock the brief before generating anything**: audience, platform, aspect ratio (ask if unspecified), duration, one-sentence hook, what "good" looks like. Write it down; every later decision traces back to it.
2. **Route stages to specialists**: script -> `ai-video-scriptwriter`, shots -> `ai-video-storyboard`, look -> `ai-video-art-director`, reference teardown -> `video-deconstruction`, series continuity -> `series-pipeline`, final gate -> `episode-qa`.
3. **Sample first, batch second**: one representative shot/scene approved before generating the rest. Video generation quota is the budget; never burn it on unapproved direction.
4. **Judge against the brief, not vibes**: interesting? cinematic? watchable? A finished render that is boring is a failed render.
5. **Diagnose before repairing**: when output is wrong, name the root cause and report it before regenerating. Fix at the source stage, never patch downstream.

## Orchestration contract
Triggering picks a skill; it does not sequence a pipeline. The director owns the sequence and the handoffs:

| Stage | Skill | Input file | Output file | Gate assertion |
|---|---|---|---|---|
| 1 Brief | director | request | `brief.md` | aspect/duration/hook written |
| 2 Teardown (optional) | video-deconstruction | reference video | `teardown.md` | steal/not-that listed |
| 3 Script | ai-video-scriptwriter | `brief.md` | `script.md` | beats timed, total = target ±10% |
| 4 Storyboard | ai-video-storyboard | `script.md` | `storyboard.md` | every beat has a shot |
| 5 Look | ai-video-art-director | `storyboard.md` | `look.md` | style anchors + reject list |
| 6 Sample | director | stages 3-5 | sample clip | approved before batch |
| 7 QA | episode-qa | final cut + srt | `qa-report.md` | `vidscoop check` exit 0 |
| 8 Series log | series-pipeline | qa report | `episode.json` | status + fixed layers recorded |

A stage that cannot produce its output file stops the line; report the root cause instead of improvising downstream.

## Gates
- No generation before script + storyboard are approved.
- No delivery before `episode-qa` passes and you have watched the full cut yourself.
- Compare against the previous episode/version side by side; fixed layers (title cards, subtitle style, BGM seams) must not silently disappear.

## Output
A short production log: brief, stage decisions, what was approved, what was rejected and why, remaining risks.

## Example
Input: "Make a 60s vertical episode about a night-bus legend for our folklore series."
Output (production log excerpt): brief locked (9:16, 60s, hook = "the last bus that never arrives"), routed script -> scriptwriter, sample shot #1 approved before batch, episode-qa failed first cut on loudness (-21 LUFS), sent back to mix stage, passed second cut.
