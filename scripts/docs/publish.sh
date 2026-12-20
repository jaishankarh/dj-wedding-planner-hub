#!/usr/bin/env bash
# Publish the docs site to one environment (ADR-026/028, Spec 0.4 #95).
#   scripts/docs/publish.sh <staging|production> <hosted-dir>
# <hosted-dir> is the layout `scripts/dev/docs.sh assemble` writes (full build at the root, staff
# build under manuals/). Run only by the deploy workflows, with that environment's AWS role:
# staging by deploy-staging.yml, production by deploy-production.yml and nothing else.
# Reads the bucket, distribution and key-value store the stack wrote under
# /wedding/<environment>/docs/, copies the Docs Pass key(s) from SSM into the edge function's
# key-value store (a missing previous key is removed from it), syncs the site and invalidates
# CloudFront. Never prints a key.
set -euo pipefail

environment="${1:-}"
site="${2:-}"
case "$environment" in staging|production) ;; *) echo "usage: publish.sh <staging|production> <hosted-dir>" >&2; exit 2 ;; esac
if [ ! -f "$site/index.html" ] || [ ! -f "$site/manuals/index.html" ]; then
  echo "publish.sh: $site is not an assembled docs site (needs index.html and manuals/index.html)" >&2
  exit 2
fi

region="${AWS_REGION:-ap-south-1}"
base="/wedding/${environment}"
# A missing parameter is named (the AWS error doesn't say which): /docs/* come from the stack,
# docs-pass-key is entered by hand (getting-started).
param() {
  aws ssm get-parameter --region "$region" --name "$1" --query Parameter.Value --output text "${@:2}" \
    || { echo "publish.sh: can't read SSM parameter $1 (not created yet? see troubleshooting)" >&2; return 1; }
}

bucket="$(param "$base/docs/bucket")"
distribution="$(param "$base/docs/distribution-id")"
kvs="$(param "$base/docs/key-value-store-arn")"

# --- the pass keys, from SSM into the key-value store (never into code or state)
current="$(param "$base/docs-pass-key" --with-decryption)"
echo "::add-mask::${current}" 2>/dev/null || true
previous=""
previous="$(param "$base/docs-pass-previous-key" --with-decryption 2>/dev/null)" || previous=""
[ -z "$previous" ] || echo "::add-mask::${previous}"

etag() { aws cloudfront-keyvaluestore describe-key-value-store --kvs-arn "$kvs" --query ETag --output text; }
tag="$(etag)"
tag="$(aws cloudfront-keyvaluestore put-key --kvs-arn "$kvs" --key docs-pass-current --value "$current" --if-match "$tag" --query ETag --output text)"
if [ -n "$previous" ]; then
  tag="$(aws cloudfront-keyvaluestore put-key --kvs-arn "$kvs" --key docs-pass-previous --value "$previous" --if-match "$tag" --query ETag --output text)"
else
  # Absent previous key: remove any old one (the key may not exist, which is fine).
  aws cloudfront-keyvaluestore delete-key --kvs-arn "$kvs" --key docs-pass-previous --if-match "$tag" --query ETag --output text >/dev/null 2>&1 || true
fi
echo "docs: pass keys updated (${environment})"

# --- the pages
aws s3 sync "$site" "s3://${bucket}" --delete --only-show-errors --region "$region"
aws cloudfront create-invalidation --distribution-id "$distribution" --paths '/*' >/dev/null
echo "docs: published to ${environment}"
