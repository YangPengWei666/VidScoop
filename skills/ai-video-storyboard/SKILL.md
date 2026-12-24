---
name: ai-video-storyboard
description: Convert a beat table into a shot list: one shot per beat with shot size, camera movement, transition and generation notes. Use after the script is approved, before any image/video generation.
---

# AI Video Storyboard

## Rules
- One beat = one shot unless the beat clearly needs a cut; every extra shot costs generation quota.
- Specify per shot: shot size (wide/medium/close-up), camera movement (static/push/pan/track/handheld), subject action, transition in.
- Camera movement must be motivated. A slow push-in added "for feel" on a static scene reads as jitter — if the scene is still, keep the camera still and let performance or sound carry it.
- Mark which shots need character/scene reference images (continuity locks from `ai-video-art-director`) and which are free.
- Total shot durations must sum to the target runtime; check arithmetic before handing off.

## Output: shot list
| Shot | Beat | Seconds | Size | Camera | Action | Ref needed | Transition |
|------|------|---------|------|--------|--------|------------|------------|

## Example
Input: beat 2 above (girl shakes machine, 6s).
Output row: | 2 | 2 | 6s | Wide | Static | Girl shakes machine, can drops late | Character + station refs | Hard cut on rattle |
Note: static camera because the comedy is in the timing, not the move.
