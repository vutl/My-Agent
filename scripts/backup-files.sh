#!/usr/bin/env bash
# Off-site copy of Aya's files to the same Cloudflare R2 bucket as the DB replica (scripts/litestream.yml).
# app.db is replicated by Litestream; this copies what the DB points at:
#   pdf/                 the document library (indexed PDFs)
#   data/artifacts/      figures and tables cut from library documents (re-making them costs vision calls)
#   data/research_kept/  figures kept from research sources
#   data/career/         the career profile (personal data, the source of every CV)
#   ~/Aya/               files Aya made: research report PDFs, charts, documents
# Objects are encrypted with SSE-C using the Litestream key (~/.aya/litestream-sse.key); keep a copy of
# that key off this Mac. A file deleted or changed locally is moved under files-history/<date>/ in the
# bucket, never lost. Usage: scripts/backup-files.sh [--dry-run]   Restore: scripts/restore-files.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KEY_FILE="$HOME/.aya/litestream-sse.key"
[ -r "$KEY_FILE" ] || { echo "missing $KEY_FILE" >&2; exit 1; }
set -a
eval "$(grep -E '^(LITESTREAM_ACCESS_KEY_ID|LITESTREAM_SECRET_ACCESS_KEY|AYA_R2_ENDPOINT|AYA_R2_BUCKET)=' "$ROOT/backend/.env")"
set +a
# The remote is defined by environment variables only, so no credentials are written to an rclone config file.
export RCLONE_CONFIG_AYAR2_TYPE=s3 RCLONE_CONFIG_AYAR2_PROVIDER=Cloudflare
export RCLONE_CONFIG_AYAR2_ACCESS_KEY_ID="$LITESTREAM_ACCESS_KEY_ID"
export RCLONE_CONFIG_AYAR2_SECRET_ACCESS_KEY="$LITESTREAM_SECRET_ACCESS_KEY"
export RCLONE_CONFIG_AYAR2_ENDPOINT="$AYA_R2_ENDPOINT" RCLONE_CONFIG_AYAR2_REGION=auto
export RCLONE_CONFIG_AYAR2_SSE_CUSTOMER_ALGORITHM=AES256
RCLONE_CONFIG_AYAR2_SSE_CUSTOMER_KEY_BASE64="$(tr -d '\n' < "$KEY_FILE")"
export RCLONE_CONFIG_AYAR2_SSE_CUSTOMER_KEY_BASE64
export RCLONE_CONFIG_AYAR2_NO_CHECK_BUCKET=true
STAMP="$(date +%Y-%m-%dT%H%M)"
RCLONE="$(command -v rclone || echo /opt/homebrew/bin/rclone)"
status=0
for pair in "pdf:$ROOT/pdf" "artifacts:$ROOT/data/artifacts" "research_kept:$ROOT/data/research_kept" \
            "career:$ROOT/data/career" \
            "aya-home:$HOME/Aya"; do
  name="${pair%%:*}" dir="${pair#*:}"
  [ -d "$dir" ] || continue
  # SSE-C objects have no readable MD5 to the server, so compare by size and modification time.
  "$RCLONE" sync "$dir" "ayar2:$AYA_R2_BUCKET/files/$name" --backup-dir "ayar2:$AYA_R2_BUCKET/files-history/$STAMP/$name" \
    --exclude ".DS_Store" --exclude "*.tmp" --links --fast-list --transfers 4 "$@" || status=$?
done
echo "$(date '+%F %T') backup-files exit=$status"
exit "$status"
