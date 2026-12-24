# Series template
Copy this folder per series. Fixed layer lives in `series_config.yaml`;
an episode overrides it only via `fixed_layer_overrides` in its
`episode.json` (override chain: episode > series > skill defaults).
Only `episode.json` + one of script/storyboard are mandatory per episode.
`authoring_state.json` carries continuity (open hooks, used topics) so
episode N+1 never repeats or contradicts episode N. Resume work by
picking the smallest episode whose status is not `published`.
