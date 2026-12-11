#!/bin/sh
# Local/CI stand-in for Cloudflare R2: a single-node SeaweedFS S3 gateway. Never deployed.
# Renders the S3 identities from the environment, creates both buckets, then runs.
#   app        - the API's key: read/write/list on the media and uploads buckets
#   anonymous  - public read on the media bucket only (product images are public, like R2's
#                public bucket domain). Customer uploads are private: browsers reach them only
#                through short-lived presigned URLs the API signs.
set -eu
: "${S3_ACCESS_KEY_ID:?set S3_ACCESS_KEY_ID}"
: "${S3_SECRET_ACCESS_KEY:?set S3_SECRET_ACCESS_KEY}"
: "${MEDIA_BUCKET:?set MEDIA_BUCKET}"
: "${UPLOADS_BUCKET:?set UPLOADS_BUCKET}"

# Keys are generated as hex (infra/scripts/init-env.sh), so they are JSON-safe; refuse others.
case "$S3_ACCESS_KEY_ID$S3_SECRET_ACCESS_KEY$MEDIA_BUCKET$UPLOADS_BUCKET" in
  *[!0-9A-Za-z-]*) echo "S3 keys and bucket must be alphanumeric or '-'" >&2; exit 1 ;;
esac

umask 077
cat > /tmp/s3.json <<JSON
{
  "identities": [
    {
      "name": "app",
      "credentials": [{ "accessKey": "$S3_ACCESS_KEY_ID", "secretKey": "$S3_SECRET_ACCESS_KEY" }],
      "actions": [
        "Read:$MEDIA_BUCKET", "Write:$MEDIA_BUCKET", "List:$MEDIA_BUCKET",
        "Read:$UPLOADS_BUCKET", "Write:$UPLOADS_BUCKET", "List:$UPLOADS_BUCKET"
      ]
    },
    { "name": "anonymous", "actions": ["Read:$MEDIA_BUCKET"] }
  ]
}
JSON

exec /usr/bin/weed mini \
  -dir=/data \
  -ip="${MEDIA_HOST:-media}" -ip.bind=0.0.0.0 \
  -s3.config=/tmp/s3.json -s3.iam=false -s3.autoCreateBucket=false \
  -bucket="$MEDIA_BUCKET,$UPLOADS_BUCKET" \
  -webdav=false -admin.ui=false -admin.allowInsecureBind=false -master.telemetry=false \
  -s3.port.iceberg=0 -s3.port.lance=0
