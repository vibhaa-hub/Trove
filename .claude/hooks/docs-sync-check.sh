#!/usr/bin/env bash
# Stop hook: if app code changed after the last docs sync, ask Claude to
# update the Claude Docs (listed in CLAUDE.md) before it finishes. Marker: .claude/docs-synced
cd "$(dirname "$0")/../.." || exit 0
input=$(cat)
# Never block twice in a row (prevents a stop loop).
echo "$input" | grep -q '"stop_hook_active"[[:space:]]*:[[:space:]]*true' && exit 0
marker=.claude/docs-synced
[ -f "$marker" ] || { touch "$marker"; exit 0; }
changed=$(find trove_agent frontend/src deploy Dockerfile docker-compose.yml .env.example \
  -type f -newer "$marker" \
  -not -path '*/__pycache__/*' -not -name '*.pyc' -not -path 'trove_agent/web/*' 2>/dev/null | head -20)
[ -z "$changed" ] && exit 0
files=$(echo "$changed" | tr '\n' ' ')
cat <<JSON
{"decision":"block","reason":"Code changed since the docs were last synced: ${files}. Check whether these changes alter behaviour, commands, settings, screens, API, tests, secrets, data handling or architecture. If yes, update the affected Claude Docs listed in CLAUDE.md (architecture, operating guide, privacy, testing, security, API reference, decision log) in ASD-STE100 style, plus README.md/QUICKSTART.md/docs/README.md if affected. Then run: touch .claude/docs-synced. If no doc change is needed, just run the touch command."}
JSON
