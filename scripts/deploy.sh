#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${AWS_REGION:?}" "${EKS_CLUSTER:?}" "${ECR_REPOSITORY:?}" "${RELAY_HOST:?}" "${IMAGE_TAG:?}"
[[ "$IMAGE_TAG" =~ ^[0-9a-f]{40}-[0-9]+-[0-9]+$ ]]
[[ "$RELAY_HOST" =~ ^[a-z0-9.-]+$ ]]
account=$(aws sts get-caller-identity --query Account --output text)
registry="$account.dkr.ecr.$AWS_REGION.amazonaws.com"
[[ "$ECR_REPOSITORY" == "$registry/"* ]] || { echo 'Account or region mismatch' >&2; exit 1; }
state=$(mktemp -d)
export KUBECONFIG="$state/kubeconfig" DOCKER_CONFIG="$state/docker"
trap 'rm -rf -- "$state"' EXIT
aws eks update-kubeconfig --name "$EKS_CLUSTER" --region "$AWS_REGION" --kubeconfig "$KUBECONFIG" >/dev/null
aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$registry" >/dev/null
image="$ECR_REPOSITORY:$IMAGE_TAG"
docker build --platform linux/amd64 -t "$image" .
docker push "$image"
helm upgrade --install relay infra/k8s --namespace relay --atomic --wait --timeout 10m \
  --set-string image="$image" --set-string host="$RELAY_HOST" --set ingress.enabled=true
kubectl -n relay rollout status deploy/relay-web --timeout=120s
kubectl -n relay rollout status deploy/relay-worker --timeout=120s
