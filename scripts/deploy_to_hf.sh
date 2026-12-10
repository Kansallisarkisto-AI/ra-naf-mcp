#!/usr/bin/env bash
# Upload this project to a Hugging Face Space (creating it if it does not exist yet). Re-run it to deploy an update.
#
#   scripts/deploy_to_hf.sh <owner/space-name>
#
# Needs: pip install -U "huggingface_hub[cli]", and a login: `hf auth login` (a token with write access), or HF_TOKEN set.
# The repository's README.md is for GitHub, so it is not uploaded: the Space's own README (with the YAML settings Hugging Face
# reads) is hf/README.md, uploaded as README.md. The GitHub Action does the same.
set -euo pipefail

SPACE="${1:?Usage: $0 <owner/space-name>}"
cd "$(dirname "$0")/.."

hf repo create "$SPACE" --repo-type space --space-sdk docker --exist-ok
hf upload "$SPACE" . . --repo-type space \
  --exclude "README.md" --exclude "hf/*" --exclude "tests/*" --exclude "scripts/*" --exclude ".github/*" \
  --exclude "__pycache__/*" --exclude "*.zip" --exclude ".pytest_cache/*" --exclude "docker-compose.yaml" --exclude ".gitignore"
hf upload "$SPACE" hf/README.md README.md --repo-type space

echo
echo "Uploaded. Build and logs: https://huggingface.co/spaces/${SPACE}"
echo "Check it with: python scripts/check_space.py https://<owner>-<space-name>.hf.space/ra-naf-mcp"