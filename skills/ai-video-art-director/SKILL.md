---
name: ai-video-art-director
description: Lock the visual system for an AI video: style anchor, palette, lighting, character and scene reference sheets, so every generated shot looks like the same production. Use before generating frames for a series or multi-shot piece.
---

# AI Video Art Director

## Deliverables
1. **Style anchor**: 3-5 reference frames or a precise written anchor (era, lens feel, color temperature, contrast). "Cinematic" alone is not an anchor.
2. **Palette + lighting rules**: dominant colors, what light sources exist in-world, day/night defaults. Bright, natural color unless the brief says otherwise.
3. **Character lock sheet**: face, hair, wardrobe per character, with reference images; state what must never change between shots.
4. **Scene lock sheet**: recurring locations with fixed geography (where doors/windows/furniture sit) so reverse angles agree.

## Rules
- Consistency beats beauty: a slightly plain shot that matches the series is worth more than a gorgeous shot from another movie.
- Text overlays and titles are a separate layer: never bake layout decisions into generated frames; keep faces clear of title-safe areas.
- When a generated shot breaks the lock (face drift, wardrobe change), reject and regenerate that shot — do not accept and hope nobody notices.

## Example
Style anchor: "1990s county-town night, sodium-vapor orange vs teal shadow, 35mm grain, practical light only."
Character lock: host A — black bob, red scarf in every episode, never hats. Scene lock: studio wall left of frame, window right, desk lamp always on.
Reject example: a generated shot with daylight through the window breaks the anchor; regenerate, do not color-grade around it.
