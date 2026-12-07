#!/usr/bin/env bash
# Restore Aya's backed-up files (scripts/backup-files.sh) from Cloudflare R2 into a NEW folder.
# Usage: scripts/restore-files.sh <empty-output-dir> [pdf|artifacts|research_kept|career|aya-home]
# Older versions of changed or deleted files are under files-history/<date>/ in the bucket.
# Needs backend/.env R2 settings and ~/.aya/litestream-sse.key.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:?output directory}"; ONLY="${2:-}"
[ ! -e "$OUT" ] || [ -z "$(ls -A "$OUT")" ] || { echo "$OUT is not empty; choose another path" >&2; exit 1; }
set -a
eval "$(grep -E '^(LITESTREAM_ACCESS_KEY_ID|LITESTREAM_SECRET_ACCESS_KEY|AYA_R2_ENDPOINT|AYA_R2_BUCKET)=' "$ROOT/backend/.env")"
set +a
export RCLONE_CONFIG_AYAR2_TYPE=s3 RCLONE_CONFIG_AYAR2_PROVIDER=Cloudflare
export RCLONE_CONFIG_AYAR2_ACCESS_KEY_ID="$LITESTREAM_ACCESS_KEY_ID"
export RCLONE_CONFIG_AYAR2_SECRET_ACCESS_KEY="$LITESTREAM_SECRET_ACCESS_KEY"
export RCLONE_CONFIG_AYAR2_ENDPOINT="$AYA_R2_ENDPOINT" RCLONE_CONFIG_AYAR2_REGION=auto
export RCLONE_CONFIG_AYAR2_SSE_CUSTOMER_ALGORITHM=AES256 RCLONE_CONFIG_AYAR2_NO_CHECK_BUCKET=true
RCLONE_CONFIG_AYAR2_SSE_CUSTOMER_KEY_BASE64="$(tr -d '\n' < "$HOME/.aya/litestream-sse.key")"
export RCLONE_CONFIG_AYAR2_SSE_CUSTOMER_KEY_BASE64
mkdir -p "$OUT"
for name in pdf artifacts research_kept career aya-home; do
  [ -z "$ONLY" ] || [ "$ONLY" = "$name" ] || continue
  rclone copy "ayar2:$AYA_R2_BUCKET/files/$name" "$OUT/$name" --links --transfers 4
done
echo "restored into $OUT"
