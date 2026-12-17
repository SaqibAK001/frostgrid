#!/usr/bin/env bash
set -euo pipefail
REGION="${AWS_REGION:-ap-south-1}"
STACK="${STACK_NAME:-frostgrid}"
REPO="${ECR_REPO:-frostgrid}"
aws cloudformation delete-stack --region "$REGION" --stack-name "$STACK"
aws cloudformation wait stack-delete-complete --region "$REGION" --stack-name "$STACK"
if [[ "${DELETE_ECR:-no}" == "yes" ]]; then
  aws ecr delete-repository --region "$REGION" --repository-name "$REPO" --force
else
  echo "ECR repository retained. Set DELETE_ECR=yes to delete it (including all images)."
fi
