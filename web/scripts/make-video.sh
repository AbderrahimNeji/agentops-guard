#!/usr/bin/env bash
# Converts the recorded captioned walkthrough to an H.264 MP4 (needs ffmpeg).
# Usage: scripts/make-video.sh [output.mp4]
set -euo pipefail
cd "$(dirname "$0")/.."
video="$(ls -t demo/out/*video*/video.webm | head -1)"
out="${1:-demo/agentops-guard.mp4}"
ffmpeg -y -loglevel error -i "$video" -c:v libx264 -preset slow -crf 20 -pix_fmt yuv420p -r 30 -movflags +faststart "$out"
ls -lh "$out"
ffprobe -v error -show_entries format=duration -of csv=p=0 "$out"
