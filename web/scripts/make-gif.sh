#!/usr/bin/env bash
# Converts the recorded demo video to docs/demo.gif (needs ffmpeg).
set -euo pipefail
cd "$(dirname "$0")/.."
video="$(ls -t demo/out/*/video.webm | head -1)"
out=../docs/demo.gif
ffmpeg -y -loglevel error -i "$video" -vf "fps=6,scale=900:-1:flags=lanczos,palettegen=max_colors=96:stats_mode=diff" /tmp/agentops-palette.png
ffmpeg -y -loglevel error -i "$video" -i /tmp/agentops-palette.png \
  -lavfi "fps=6,scale=900:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle" "$out"
ls -lh "$out"
