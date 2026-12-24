# Cookbook
Every recipe is copy-paste; replace `video.mp4` with your file.

## Break down a reference video into a storyboard
`vidscoop analyze ref.mp4 -o ref-out --srt ref.srt`
Produces `ref-out/report.html` (storyboard), `report.md`, `shots.json`
(with per-cut `cut_score`), `shots.csv`, keyframes. Too few shots?
Lower `--threshold` (0.4 -> 0.25); too many, raise it.

## Check an episode before publishing
`vidscoop check ep.mp4 --srt ep.srt --preset web --lang zh`
Exit 0 = ship, 1 = fix the FAIL lines, 2 = usage/environment error.
Broadcast delivery: `--preset broadcast` (-23 LUFS, EBU R128).

## Compare rhythm against the previous episode
`vidscoop analyze ep.mp4 -o ep-out --json | grep -A8 rhythm`
Watch avg shot length and cuts/min drift across a series.

## Feed results to an agent skill
`vidscoop check ep.mp4 --json` prints only JSON on stdout; the
episode-qa skill consumes it and routes each FAIL to its stage owner.

## Start a new series
Copy `docs/series-template/`, fill the fixed layer once, then per
episode only `episode.json` + script/storyboard are mandatory.
