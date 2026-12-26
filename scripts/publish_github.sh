#!/usr/bin/env bash
# Explicit operator workflow: create a NEW public repository from this folder.
# Does not accept credentials, force-push, or overwrite an existing repository.
set -euo pipefail
cd "$(dirname "$0")/.."
command -v gh >/dev/null || { echo "Install GitHub CLI first."; exit 1; }
gh auth status >/dev/null 2>&1 || { echo "Run gh auth login on your own machine first."; exit 1; }
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  if [[ "$(git rev-parse --show-toplevel)" != "$PWD" ]]; then echo "This folder is inside another repository; extract to a separate directory."; exit 1; fi
  if git remote | grep -q .; then echo "Existing Git remote detected. Review and push manually."; exit 1; fi
else
  git init -b main
fi
name="${1:-ragscale-enterprise}"
[[ "$name" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "Invalid repository name."; exit 1; }
owner="$(gh api user --jq .login)"
if gh repo view "$owner/$name" >/dev/null 2>&1; then echo "$owner/$name already exists. No changes made."; exit 1; fi
printf 'This will publish original source and sample data publicly as %s/%s. Continue? [y/N] ' "$owner" "$name"
read -r answer
[[ "$answer" == [Yy] ]] || exit 0
git add --all
if git diff --cached --name-only | grep -E '(^|/)(\.env($|\.production)|secrets/|archives/|artifacts/|models/|.*\.safetensors$|.*\.pdf$)' ; then echo "Sensitive or unexpected file detected. Inspect staged files."; exit 1; fi
git diff --cached --stat
git diff --cached --quiet || git commit -m "Release RAGScale Enterprise v3"
git rev-parse HEAD >/dev/null
gh repo create "$owner/$name" --public --source=. --remote=origin --push --description "Enterprise RAG stack with Qdrant, Redis, vLLM, verification, semantic chunking and Kubernetes"
echo "Published: https://github.com/$owner/$name"
