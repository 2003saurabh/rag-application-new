#!/usr/bin/env bash
#
# Setup AWS Cognito User Pool for RAG Chatbot
#
# Usage:
#   ./setup-cognito.sh [REGION] [ADMIN_EMAIL] [ADMIN_PASSWORD]
#
# Example:
#   ./setup-cognito.sh ap-south-1 admin@example.com MyP@ssw0rd123
#
# Prerequisites:
#   - AWS CLI installed and configured
#   - jq installed (for JSON parsing)

set -euo pipefail

REGION="${1:-ap-south-1}"
ADMIN_EMAIL="${2:?Usage: ./setup-cognito.sh [REGION] ADMIN_EMAIL ADMIN_PASSWORD}"
ADMIN_PASSWORD="${3:?Usage: ./setup-cognito.sh [REGION] ADMIN_EMAIL ADMIN_PASSWORD}"
POOL_NAME="rag-chatbot-pool"
CLIENT_NAME="rag-chatbot-client"
DOMAIN_PREFIX="rag-chatbot-$(date +%s)"

echo "============================================"
echo "  RAG Chatbot — Cognito Setup"
echo "  Region: ${REGION}"
echo "============================================"
echo ""

# ---------------------------------------------------------------
# 1. Create User Pool
# ---------------------------------------------------------------
echo "==> Creating User Pool: ${POOL_NAME}..."

POOL_ID=$(aws cognito-idp create-user-pool \
  --pool-name "$POOL_NAME" \
  --region "$REGION" \
  --auto-verified-attributes email \
  --username-attributes email \
  --policies '{
    "PasswordPolicy": {
      "MinimumLength": 8,
      "RequireUppercase": true,
      "RequireLowercase": true,
      "RequireNumbers": true,
      "RequireSymbols": false
    }
  }' \
  --schema '[
    {"Name":"email","Required":true,"Mutable":true,"AttributeDataType":"String"}
  ]' \
  --query 'UserPool.Id' \
  --output text)

echo "    User Pool ID: ${POOL_ID}"

# ---------------------------------------------------------------
# 2. Create App Client
# ---------------------------------------------------------------
echo "==> Creating App Client: ${CLIENT_NAME}..."

CLIENT_ID=$(aws cognito-idp create-user-pool-client \
  --user-pool-id "$POOL_ID" \
  --client-name "$CLIENT_NAME" \
  --region "$REGION" \
  --no-generate-secret \
  --explicit-auth-flows ALLOW_USER_PASSWORD_AUTH ALLOW_REFRESH_TOKEN_AUTH ALLOW_USER_SRP_AUTH \
  --supported-identity-providers COGNITO \
  --callback-urls '["http://localhost:5173/login","http://localhost:3000/login"]' \
  --logout-urls '["http://localhost:5173/login","http://localhost:3000/login"]' \
  --allowed-o-auth-flows code implicit \
  --allowed-o-auth-scopes openid email profile \
  --allowed-o-auth-flows-user-pool-client \
  --query 'UserPoolClient.ClientId' \
  --output text)

echo "    App Client ID: ${CLIENT_ID}"

# ---------------------------------------------------------------
# 3. Set up Hosted UI Domain
# ---------------------------------------------------------------
echo "==> Setting up Cognito domain: ${DOMAIN_PREFIX}..."

aws cognito-idp create-user-pool-domain \
  --user-pool-id "$POOL_ID" \
  --domain "$DOMAIN_PREFIX" \
  --region "$REGION" 2>/dev/null || echo "    (Domain may already exist)"

COGNITO_DOMAIN="https://${DOMAIN_PREFIX}.auth.${REGION}.amazoncognito.com"
echo "    Cognito Domain: ${COGNITO_DOMAIN}"

# ---------------------------------------------------------------
# 4. Create Groups: admin and users
# ---------------------------------------------------------------
echo "==> Creating groups..."

aws cognito-idp create-group \
  --user-pool-id "$POOL_ID" \
  --group-name "admin" \
  --description "Administrators — can upload and manage documents" \
  --region "$REGION"
echo "    Created group: admin"

aws cognito-idp create-group \
  --user-pool-id "$POOL_ID" \
  --group-name "users" \
  --description "Regular chat users" \
  --region "$REGION"
echo "    Created group: users"

# ---------------------------------------------------------------
# 5. Create Admin User
# ---------------------------------------------------------------
echo "==> Creating admin user: ${ADMIN_EMAIL}..."

aws cognito-idp admin-create-user \
  --user-pool-id "$POOL_ID" \
  --username "$ADMIN_EMAIL" \
  --user-attributes Name=email,Value="$ADMIN_EMAIL" Name=email_verified,Value=true \
  --temporary-password "$ADMIN_PASSWORD" \
  --message-action SUPPRESS \
  --region "$REGION"

# Set permanent password (skip force-change)
aws cognito-idp admin-set-user-password \
  --user-pool-id "$POOL_ID" \
  --username "$ADMIN_EMAIL" \
  --password "$ADMIN_PASSWORD" \
  --permanent \
  --region "$REGION"

# Add to admin and users groups
aws cognito-idp admin-add-user-to-group \
  --user-pool-id "$POOL_ID" \
  --username "$ADMIN_EMAIL" \
  --group-name "admin" \
  --region "$REGION"

aws cognito-idp admin-add-user-to-group \
  --user-pool-id "$POOL_ID" \
  --username "$ADMIN_EMAIL" \
  --group-name "users" \
  --region "$REGION"

echo "    Admin user created and added to admin + users groups"

# ---------------------------------------------------------------
# 6. Save config to file
# ---------------------------------------------------------------
CONFIG_FILE="$(dirname "$0")/../cognito-config.json"

cat > "$CONFIG_FILE" << EOF
{
  "region": "${REGION}",
  "userPoolId": "${POOL_ID}",
  "appClientId": "${CLIENT_ID}",
  "domain": "${COGNITO_DOMAIN}",
  "domainPrefix": "${DOMAIN_PREFIX}",
  "adminEmail": "${ADMIN_EMAIL}"
}
EOF

echo ""
echo "============================================"
echo "  Setup Complete!"
echo "============================================"
echo ""
echo "Config saved to: ${CONFIG_FILE}"
echo ""
echo "Add these to your .env file:"
echo ""
echo "  COGNITO_USER_POOL_ID=${POOL_ID}"
echo "  COGNITO_APP_CLIENT_ID=${CLIENT_ID}"
echo "  COGNITO_DOMAIN=${COGNITO_DOMAIN}"
echo ""
echo "Add these to your frontend .env:"
echo ""
echo "  VITE_COGNITO_USER_POOL_ID=${POOL_ID}"
echo "  VITE_COGNITO_CLIENT_ID=${CLIENT_ID}"
echo ""
echo "Admin login:"
echo "  Email: ${ADMIN_EMAIL}"
echo "  Password: (the one you provided)"
echo ""
