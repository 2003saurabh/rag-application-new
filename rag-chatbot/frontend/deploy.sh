#!/usr/bin/env bash
#
# Deploy React frontend to S3 and invalidate CloudFront cache.
#
# Usage:
#   ./deploy.sh <S3_BUCKET> <CLOUDFRONT_DISTRIBUTION_ID>
#
# Example:
#   ./deploy.sh my-rag-chatbot-frontend E1A2B3C4D5E6F7
#
# Prerequisites:
#   - AWS CLI configured with appropriate credentials
#   - Node.js and npm installed
#   - S3 bucket and CloudFront distribution already created (see docs/frontend-deployment.md)

set -euo pipefail

S3_BUCKET="${1:?Usage: ./deploy.sh <S3_BUCKET> <CLOUDFRONT_DISTRIBUTION_ID>}"
CF_DISTRIBUTION_ID="${2:?Usage: ./deploy.sh <S3_BUCKET> <CLOUDFRONT_DISTRIBUTION_ID>}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "==> Installing dependencies..."
npm ci

echo "==> Building React app..."
npm run build

echo "==> Syncing dist/ to s3://${S3_BUCKET}..."
aws s3 sync dist/ "s3://${S3_BUCKET}" \
  --delete \
  --cache-control "public, max-age=31536000, immutable" \
  --exclude "index.html"

# index.html should not be cached aggressively so new deploys take effect immediately
aws s3 cp dist/index.html "s3://${S3_BUCKET}/index.html" \
  --cache-control "no-cache, no-store, must-revalidate"

echo "==> Invalidating CloudFront cache..."
aws cloudfront create-invalidation \
  --distribution-id "$CF_DISTRIBUTION_ID" \
  --paths "/*" \
  --query 'Invalidation.Id' \
  --output text

echo "==> Deploy complete."
