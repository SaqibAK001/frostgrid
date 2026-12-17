#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_PROFILE="${AWS_PROFILE:-frostgrid-deploy}"
export AWS_REGION="${AWS_REGION:-ap-south-1}"
STACK="${STACK_NAME:-frostgrid-v4}"
REPO="${ECR_REPO:-frostgrid-v4}"
TAG="$(date -u +%Y%m%d%H%M%S)"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
REGISTRY="$ACCOUNT.dkr.ecr.$AWS_REGION.amazonaws.com"
IMAGE="$REGISTRY/$REPO:$TAG"
PARAM_ARN="arn:aws:ssm:$AWS_REGION:$ACCOUNT:parameter/$STACK/groq-api-key"

# Only update an existing stack and repository; avoid accidentally creating
# additional deployment resources or resetting existing certificate parameters.
aws cloudformation describe-stacks --stack-name "$STACK" --region "$AWS_REGION" >/dev/null
aws ecr describe-repositories --repository-names "$REPO" --region "$AWS_REGION" >/dev/null
aws cloudformation validate-template --region "$AWS_REGION" --template-body file://infra/cloudformation.yaml >/dev/null
docker info >/dev/null

# Work around the Git Bash/Windows Docker Desktop credential helper failure
# using a temporary, isolated config. Never store the Groq key in Docker.
ENDPOINT=$(docker context inspect "$(docker context show)" --format '{{.Endpoints.docker.Host}}')
TEMP_CONFIG=$(mktemp -d)
trap 'rm -rf -- "$TEMP_CONFIG"' EXIT
printf '{"auths":{"%s":{}}}\n' "$REGISTRY" > "$TEMP_CONFIG/config.json"
if command -v cygpath >/dev/null 2>&1; then
  export DOCKER_CONFIG="$(cygpath -w "$TEMP_CONFIG")"
else
  export DOCKER_CONFIG="$TEMP_CONFIG"
fi
export DOCKER_HOST="$ENDPOINT"
unset DOCKER_CONTEXT BUILDX_BUILDER
aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$REGISTRY"
docker build --platform linux/amd64 --tag "$IMAGE" .
docker push "$IMAGE"
aws cloudformation deploy --region "$AWS_REGION" --stack-name "$STACK" --template-file infra/cloudformation.yaml --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset --parameter-overrides "ImageUri=$IMAGE" "GroqKeyParameterArn=$PARAM_ARN" "BedrockModelId=" "BedrockRegion="
aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$STACK" --query 'Stacks[0].Outputs' --output table
