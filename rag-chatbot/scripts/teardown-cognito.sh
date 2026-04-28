#!/usr/bin/env bash
#
# Teardown AWS Cognito User Pool for RAG Chatbot
#
# Usage:
#   ./teardown-cognito.sh              (reads from cognito-config.json)
#   ./teardown-cognito.sh POOL_ID REGION DOMAIN_PREFIX
#
# Prerequisites:
#   - AWS CLI installed and configured
#   - jq installed (if using config file)

set -euo pipefail

CONFIG_FILE="$(dirname "$0")/../cognito-config.json"

if [ $# -ge 2 ]; then
  POOL_ID="$1"
  REGION="$2"
  DOMAIN_PREFIX="${3:-}"
elif [ -f "$CONFIG_FILE" ]; then
  echo "==> Reading config from ${CONFIG_FILE}..."
  POOL_ID=$(jq -r '.userPoolId' "$CONFIG_FILE")
  REGION=$(jq -r '.region' "$CONFIG_FILE")
  DOMAIN_PREFIX=$(jq -r '.domainPrefix // empty' "$CONFIG_FILE")
else
  echo "Error: No config file found and no arguments provided."
  echo ""
  echo "Usage:"
  echo "  ./teardown-cognito.sh                          (reads cognito-config.json)"
  echo "  ./teardown-cognito.sh POOL_ID REGION [DOMAIN_PREFIX]"
  exit 1
fi

echo "============================================"
echo "  RAG Chatbot — Cognito Teardown"
echo "  Region:  ${REGION}"
echo "  Pool ID: ${POOL_ID}"
echo "============================================"
echo ""

read -p "Are you sure you want to delete this Cognito User Pool? (y/N) " -n 1 -r
echo ""
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
  echo "Aborted."
  exit 0
fi

# ---------------------------------------------------------------
# 1. Delete Cognito Domain (must be removed before pool)
# ---------------------------------------------------------------
if [ -n "$DOMAIN_PREFIX" ]; then
  echo "==> Deleting Cognito domain: ${DOMAIN_PREFIX}..."
  aws cognito-idp delete-user-pool-domain \
    --user-pool-id "$POOL_ID" \
    --domain "$DOMAIN_PREFIX" \
    --region "$REGION" 2>/dev/null || echo "    (Domain already deleted or not found)"
fi

# ---------------------------------------------------------------
# 2. Delete User Pool (cascades: users, groups, clients)
# ---------------------------------------------------------------
echo "==> Deleting User Pool: ${POOL_ID}..."
aws cognito-idp delete-user-pool \
  --user-pool-id "$POOL_ID" \
  --region "$REGION"

echo "    User Pool deleted."

# ---------------------------------------------------------------
# 3. Clean up config file
# ---------------------------------------------------------------
if [ -f "$CONFIG_FILE" ]; then
  rm "$CONFIG_FILE"
  echo "==> Removed ${CONFIG_FILE}"
fi

echo ""
echo "============================================"
echo "  Teardown Complete!"
echo "============================================"
echo ""
echo "Remember to remove these from your .env files:"
echo "  COGNITO_USER_POOL_ID"
echo "  COGNITO_APP_CLIENT_ID"
echo "  COGNITO_DOMAIN"
echo "  VITE_COGNITO_USER_POOL_ID"
echo "  VITE_COGNITO_CLIENT_ID"
echo ""
