#!/usr/bin/env bash
# Publishes the local changes of Talanton to GitHub, in one command.
#
#   bash scripts/publish.sh "What changed"
#
# 1. brings the local copy up to date with GitHub (git pull --rebase);
# 2. if an update archive is waiting in ~/Downloads (talanton-update*.zip), copies it over the project;
# 3. commits everything that changed, with your message, and pushes it.
#
# Never touched: .git, .venv, .env (API keys), data_cache, output.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MESSAGE="${1:-Update Talanton}"
REMOTE="${TALANTON_REMOTE:-https://github.com/adam-amri/Talanton.git}"
cd "$REPO"

if [ ! -d .git ]; then
  echo "No git repository in $REPO." >&2
  exit 1
fi
git remote set-url origin "$REMOTE"

# 1. Up to date with GitHub first, so nothing done on the website is lost.
if [ -n "$(git status --porcelain)" ]; then
  git stash push --include-untracked --quiet --message "publish.sh"
  STASHED=1
else
  STASHED=0
fi
git pull --rebase --quiet origin main
if [ "$STASHED" = 1 ]; then
  if ! git stash pop --quiet; then
    echo "Your local changes conflict with what is on GitHub. Resolve the files listed by 'git status', then run this again." >&2
    exit 1
  fi
fi

# 2. An update from Claude, if there is one: talanton-update*.zip in Downloads,
#    or the folder Safari makes when it unzips it by itself.
UPDATE="$(ls -td "$HOME"/Downloads/talanton-update*.zip "$HOME"/Downloads/talanton-update* 2>/dev/null \
          | grep -v '\.applied' | head -n 1 || true)"
if [ -n "$UPDATE" ]; then
  echo "Applying $(basename "$UPDATE")"
  TMP="$(mktemp -d)"
  if [ -d "$UPDATE" ]; then
    cp -R "$UPDATE"/. "$TMP"/
  else
    unzip -q "$UPDATE" -d "$TMP"
  fi
  SRC="$TMP"
  if [ -d "$TMP/talanton/talanton" ]; then
    SRC="$TMP/talanton"
  elif [ "$(ls -A "$TMP" | wc -l | tr -d ' ')" = 1 ] && [ -d "$TMP/$(ls -A "$TMP")" ]; then
    SRC="$TMP/$(ls -A "$TMP")"
  fi
  if [ ! -f "$SRC/pyproject.toml" ]; then
    echo "$(basename "$UPDATE") does not look like a Talanton update: nothing applied." >&2
    exit 1
  fi
  # Leading slash: only the project's own folders are protected (examples/output is updated like the rest).
  rsync -a --checksum --delete --exclude /.git --exclude /.venv --exclude /.env --exclude /data_cache --exclude /output \
        --exclude '*.egg-info' --exclude __pycache__ --exclude .DS_Store --exclude .pytest_cache "$SRC"/ "$REPO"/
  rm -rf "$TMP"
  mv "$UPDATE" "$UPDATE.applied-$(date +%Y%m%d-%H%M%S)"
fi

# 3. Commit and push.
git add -A
if git diff --cached --quiet; then
  echo "Nothing to publish: GitHub already has this version."
  exit 0
fi
git commit --quiet -m "$MESSAGE"
git push --quiet origin main
echo "Published: $(git log -1 --format='%h %s')"
if git diff --name-only HEAD~1 HEAD | grep -q '^pyproject.toml$'; then
  echo "Dependencies changed: run 'bash scripts/setup.sh' once to update .venv."
fi
echo "https://github.com/adam-amri/Talanton"
