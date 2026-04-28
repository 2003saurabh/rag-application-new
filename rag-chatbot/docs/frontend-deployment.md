# Frontend Deployment: S3 + CloudFront

This guide covers hosting the React SPA on AWS S3 behind CloudFront.

## Prerequisites

- AWS CLI installed and configured (`aws configure`)
- Node.js 18+ and npm

## 1. Create an S3 Bucket

```bash
BUCKET_NAME="my-rag-chatbot-frontend"
AWS_REGION="ap-south-1"

aws s3api create-bucket \
  --bucket "$BUCKET_NAME" \
  --region "$AWS_REGION" \
  --create-bucket-configuration LocationConstraint="$AWS_REGION"
```

Block all public access (CloudFront will use Origin Access Control):

```bash
aws s3api put-public-access-block \
  --bucket "$BUCKET_NAME" \
  --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
```

## 2. Create a CloudFront Origin Access Control (OAC)

OAC is the recommended way to grant CloudFront access to S3 (replaces legacy OAI).

```bash
aws cloudfront create-origin-access-control \
  --origin-access-control-config \
    Name="rag-chatbot-oac",Description="OAC for RAG chatbot frontend",\
SigningProtocol=sigv4,SigningBehavior=always,OriginAccessControlOriginType=s3
```

Note the returned `Id` — you'll need it for the distribution.

## 3. Create the CloudFront Distribution

Save the following as `cf-config.json`, replacing placeholders:

```json
{
  "CallerReference": "rag-chatbot-frontend-1",
  "Comment": "RAG Chatbot Frontend",
  "DefaultRootObject": "index.html",
  "Origins": {
    "Quantity": 1,
    "Items": [
      {
        "Id": "S3-rag-chatbot",
        "DomainName": "<BUCKET_NAME>.s3.<AWS_REGION>.amazonaws.com",
        "OriginAccessControlId": "<OAC_ID>",
        "S3OriginConfig": {
          "OriginAccessIdentity": ""
        }
      }
    ]
  },
  "DefaultCacheBehavior": {
    "TargetOriginId": "S3-rag-chatbot",
    "ViewerProtocolPolicy": "redirect-to-https",
    "AllowedMethods": {
      "Quantity": 2,
      "Items": ["GET", "HEAD"]
    },
    "CachePolicyId": "658327ea-f89d-4fab-a63d-7e88639e58f6",
    "Compress": true
  },
  "CustomErrorResponses": {
    "Quantity": 1,
    "Items": [
      {
        "ErrorCode": 403,
        "ResponsePagePath": "/index.html",
        "ResponseCode": "200",
        "ErrorCachingMinTTL": 0
      }
    ]
  },
  "Enabled": true,
  "PriceClass": "PriceClass_100"
}
```

Key points in this config:

- `CustomErrorResponses` maps 403 (S3 returns 403 for missing keys when using OAC) to `/index.html` with a 200 status. This enables SPA client-side routing — all paths resolve to the React app.
- `CachePolicyId` `658327ea-f89d-4fab-a63d-7e88639e58f6` is the AWS-managed `CachingOptimized` policy.
- `PriceClass_100` limits edge locations to keep costs low. Change to `PriceClass_All` for global coverage.

Create the distribution:

```bash
aws cloudfront create-distribution \
  --distribution-config file://cf-config.json
```

Note the returned `Id` (distribution ID) and `DomainName` (e.g., `d1234abcdef.cloudfront.net`).

## 4. Add S3 Bucket Policy for CloudFront OAC

Replace `<DISTRIBUTION_ARN>` and `<BUCKET_NAME>`:

```bash
cat > bucket-policy.json << 'EOF'
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AllowCloudFrontServicePrincipal",
      "Effect": "Allow",
      "Principal": {
        "Service": "cloudfront.amazonaws.com"
      },
      "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::<BUCKET_NAME>/*",
      "Condition": {
        "StringEquals": {
          "AWS:SourceArn": "<DISTRIBUTION_ARN>"
        }
      }
    }
  ]
}
EOF

aws s3api put-bucket-policy --bucket "$BUCKET_NAME" --policy file://bucket-policy.json
```

## 5. Update Backend CORS

Set the `FRONTEND_ORIGIN` environment variable in your backend to the CloudFront domain:

```
FRONTEND_ORIGIN=https://d1234abcdef.cloudfront.net
```

## 6. Deploy

From the `rag-chatbot/frontend/` directory:

```bash
chmod +x deploy.sh
./deploy.sh <BUCKET_NAME> <DISTRIBUTION_ID>
```

The script will:
1. Install dependencies (`npm ci`)
2. Build the React app (`npm run build`)
3. Sync `dist/` to S3 with cache headers (immutable for hashed assets, no-cache for `index.html`)
4. Invalidate the CloudFront cache so changes are served immediately

## SPA Routing

The CloudFront `CustomErrorResponses` config handles SPA routing. When a user navigates to `/chat` or `/admin` directly, S3 returns a 403 (object not found with OAC). CloudFront intercepts this and serves `/index.html` with a 200 status, letting React Router handle the route client-side.
