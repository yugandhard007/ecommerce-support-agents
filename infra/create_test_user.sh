#!/usr/bin/env bash
# Create a Cognito test user linked to a demo customer, and print an ID token for curl.
#   ./infra/create_test_user.sh <user-pool-id> <client-id> <email> <customer-id e.g. C1003>
set -euo pipefail
POOL=$1 CLIENT=$2 EMAIL=$3 CUSTOMER=$4
read -rsp "Choose a test password (min 8 chars, upper/lower/number/symbol): " PASS; echo
aws cognito-idp admin-create-user --user-pool-id "$POOL" --username "$EMAIL" \
  --user-attributes Name=email,Value="$EMAIL" Name=custom:customer_id,Value="$CUSTOMER" \
  --message-action SUPPRESS >/dev/null
aws cognito-idp admin-set-user-password --user-pool-id "$POOL" --username "$EMAIL" --password "$PASS" --permanent
aws cognito-idp initiate-auth --client-id "$CLIENT" --auth-flow USER_PASSWORD_AUTH \
  --auth-parameters USERNAME="$EMAIL",PASSWORD="$PASS" --query AuthenticationResult.IdToken --output text
