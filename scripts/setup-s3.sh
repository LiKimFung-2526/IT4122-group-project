#!/usr/bin/env bash
# ============================================================================
# DILWL LMS - one-shot S3 + IAM setup for AWS Academy Learner Lab
# Creates the bucket, locks it down, tests upload/list, prints an IAM policy
# (with the bucket ARN), and shows every value you need for the app + report.
#
# Prereq: AWS CLI configured (copy from Learner Lab "AWS Details").
# Usage : bash scripts/setup-s3.sh              # auto-names bucket
#         S3_BUCKET=my-name bash scripts/setup-s3.sh   # custom name
# ============================================================================
set -uo pipefail

REGION="${AWS_REGION:-us-east-1}"

echo "==================== 0. WHO AM I ===================="
if ! aws sts get-caller-identity --output table; then
  echo "❌ AWS CLI not configured. Copy creds from Learner Lab 'AWS Details' first."
  exit 1
fi
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)

# bucket name must be globally unique + lowercase -> suffix with account id
BUCKET="${S3_BUCKET:-dilwl-lms-files-${ACCOUNT}}"

echo
echo "==================== 1. CREATE BUCKET ===================="
echo "bucket = $BUCKET   region = $REGION"
if [ "$REGION" = "us-east-1" ]; then
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" \
    2>/dev/null && echo "✅ created" || echo "ℹ️  already exists / owned by you"
else
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" \
    --create-bucket-configuration LocationConstraint="$REGION" \
    2>/dev/null && echo "✅ created" || echo "ℹ️  already exists / owned by you"
fi

echo
echo "==================== 2. SECURE DEFAULTS (block public) ===================="
aws s3api put-public-access-block --bucket "$BUCKET" \
  --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true \
  && echo "✅ public access blocked (app uses presigned URLs, no public bucket needed)"

echo
echo "==================== 3. TEST UPLOAD + LIST ===================="
echo "hello from DILWL LMS @ $(date)" > /tmp/lms-test.txt
aws s3 cp /tmp/lms-test.txt "s3://$BUCKET/course-1/lms-test.txt" && echo "✅ uploaded"
aws s3 ls "s3://$BUCKET/course-1/"

echo
echo "==================== 4. IAM POLICY (this is where the ARN is used) ===================="
cat > /tmp/lms-s3-policy.json <<JSON
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["s3:PutObject", "s3:GetObject", "s3:ListBucket", "s3:DeleteObject"],
    "Resource": ["arn:aws:s3:::$BUCKET", "arn:aws:s3:::$BUCKET/*"]
  }]
}
JSON
echo "Policy document (Resource = bucket ARN):"
cat /tmp/lms-s3-policy.json
aws iam create-policy --policy-name dilwl-lms-s3 \
  --policy-document file:///tmp/lms-s3-policy.json --output text 2>/dev/null \
  && echo "✅ IAM policy created" \
  || echo "ℹ️  IAM create skipped/denied — Learner Lab 'LabRole' already has S3 access, so the app works without this. (This block is mainly for your report.)"

echo
echo "==================== ✅ SUMMARY (screenshot this for the report) ===================="
printf '%-14s %s\n' "Account:"    "$ACCOUNT"
printf '%-14s %s\n' "Region:"     "$REGION"
printf '%-14s %s\n' "Bucket name:" "$BUCKET"
printf '%-14s %s\n' "Bucket ARN:"  "arn:aws:s3:::$BUCKET"
echo "----------------------------------------------------------------"
echo "Run app locally against S3:"
echo "  export S3_BUCKET=$BUCKET"
echo "Run app in Docker:"
echo "  docker run -p 8080:5000 -e S3_BUCKET=$BUCKET \\"
echo "    -e AWS_ACCESS_KEY_ID=... -e AWS_SECRET_ACCESS_KEY=... -e AWS_SESSION_TOKEN=... lms-web"
echo "Add to k8s/03-web.yaml ConfigMap:  S3_BUCKET: \"$BUCKET\""
echo "================================================================"
