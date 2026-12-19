#!/usr/bin/env bash
# Assemble a Hugging Face Space folder from the committed repository.
# Usage: deploy/hf/prepare_space.sh <path-to-your-cloned-space>
# Then, inside that folder: git add -A && git commit -m "Deploy" && git push
set -euo pipefail
dest="${1:?path to your cloned Space repository}"
root="$(git rev-parse --show-toplevel)"
cd "$root"
git archive HEAD | tar -x -C "$dest"
cp deploy/hf/Dockerfile "$dest/Dockerfile"
cp deploy/hf/README.md "$dest/README.md"
cp deploy/hf/Dockerfile.dockerignore "$dest/.dockerignore"
rm -rf "$dest/docs/screenshots"   # Spaces reject binary files pushed without Git LFS
echo "Space folder ready: $dest"
