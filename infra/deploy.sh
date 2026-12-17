#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
REGION="${AWS_REGION:-ap-south-1}"
STACK="${STACK_NAME:-frostgrid}"
REPO="${ECR_REPO:-frostgrid}"
TAG="${IMAGE_TAG:-$(date -u +%Y%m%d%H%M%S)}"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
REGISTRY="$ACCOUNT.dkr.ecr.$REGION.amazonaws.com"
IMAGE="$REGISTRY/$REPO:$TAG"
if ! aws ecr describe-repositories --region "$REGION" --repository-names "$REPO" >/dev/null 2>&1; then
  aws ecr create-repository --region "$REGION" --repository-name "$REPO" --image-scanning-configuration scanOnPush=true >/dev/null
fi
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY"
docker buildx build --platform linux/amd64 --tag "$IMAGE" --push .
aws cloudformation validate-template --region "$REGION" --template-body file://infra/cloudformation.yaml >/dev/null
aws cloudformation deploy --region "$REGION" --stack-name "$STACK" --template-file infra/cloudformation.yaml --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset --parameter-overrides "ImageUri=$IMAGE" "BedrockModelId=${BEDROCK_MODEL_ID:-}" "BedrockRegion=${BEDROCK_REGION:-}" "CertificateArn=${CERTIFICATE_ARN:-}"
aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" --query 'Stacks[0].Outputs' --output table
