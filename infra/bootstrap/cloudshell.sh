#!/usr/bin/env bash
# Apply (or re-apply) the bootstrap root from AWS CloudShell in ap-south-1.
# Usage, from the repo's infra/bootstrap folder in CloudShell:  bash cloudshell.sh
# Steps and what to check: docs/developer/getting-started.md -> Bootstrap the AWS account.
set -euo pipefail
cd "$(dirname "$0")"

export AWS_REGION=ap-south-1 AWS_DEFAULT_REGION=ap-south-1

# CloudShell's home folder holds only about 1 GB and the AWS provider alone is larger,
# so OpenTofu's binary and plugins live in /tmp (bigger, but wiped when the session ends;
# that's fine: they are re-downloaded). The state file stays here and is copied to S3.
work="/tmp/wedding-tofu"
export TF_DATA_DIR="${TF_DATA_DIR:-/tmp/wedding-tofu/data}"
mkdir -p "${work}/bin" "${TF_DATA_DIR}"
export PATH="${work}/bin:${PATH}"
rm -rf .terraform  # a half-installed plugin folder from an earlier run fills the home folder

# 1. OpenTofu, if CloudShell doesn't have it yet (checksum-verified GitHub release).
if ! command -v tofu >/dev/null; then
  version="${TOFU_VERSION:-$(curl -fsSI https://github.com/opentofu/opentofu/releases/latest \
    | tr -d '\r' | sed -n 's#^[Ll]ocation: .*/tag/v##p')}"
  echo "Installing OpenTofu ${version}"
  tmp="$(mktemp -d)"
  base="https://github.com/opentofu/opentofu/releases/download/v${version}"
  curl -fsSL -o "${tmp}/tofu_${version}_linux_amd64.zip" "${base}/tofu_${version}_linux_amd64.zip"
  curl -fsSL -o "${tmp}/SHA256SUMS" "${base}/tofu_${version}_SHA256SUMS"
  (cd "${tmp}" && sha256sum -c --ignore-missing SHA256SUMS)
  unzip -o -q "${tmp}/tofu_${version}_linux_amd64.zip" tofu -d "${work}/bin"
  rm -rf "${tmp}"
fi
tofu version

# 2. Which account are we in? Stop here if it is the wrong one.
account="$(aws sts get-caller-identity --query Account --output text)"
bucket="wedding-tofu-state-${account}"
echo "AWS account: ${account}  (state bucket will be ${bucket})"
read -r -p "Is this the wedding account? Type yes to go on: " answer
[ "${answer}" = "yes" ] || { echo "Stopped."; exit 1; }

# 3. A GitHub token that may set the repo's OIDC subject claim (Actions: write).
#    Typed here, kept only in this shell, never saved.
if [ -z "${GITHUB_TOKEN:-}" ]; then
  read -r -s -p "Paste the GitHub token (input hidden): " GITHUB_TOKEN
  echo
  export GITHUB_TOKEN
fi

# 4. Earlier bootstrap state, if this account was bootstrapped before.
if [ ! -f terraform.tfstate ] && aws s3api head-object --bucket "${bucket}" --key bootstrap/terraform.tfstate >/dev/null 2>&1; then
  echo "Fetching the previous bootstrap state from s3://${bucket}/bootstrap/"
  aws s3 cp "s3://${bucket}/bootstrap/terraform.tfstate" terraform.tfstate
fi

# 5. Room for the providers (the AWS one alone is several hundred MB).
free_mb="$(df -Pm "${TF_DATA_DIR}" | awk 'NR==2 {print $4}')"
echo "Free space for OpenTofu plugins in ${TF_DATA_DIR}: ${free_mb} MB"
if [ "${free_mb}" -lt 1500 ]; then
  echo "Not enough room: need about 1500 MB. Set TF_DATA_DIR to a folder with more space and run again." >&2
  exit 1
fi

# 6. Plan, confirm, apply.
tofu init -input=false
tofu plan -input=false -out=bootstrap.tfplan
read -r -p "Apply this plan? Type yes: " answer
[ "${answer}" = "yes" ] || { echo "Nothing applied."; exit 1; }
tofu apply -input=false bootstrap.tfplan
rm -f bootstrap.tfplan

# 7. Keep a copy of the bootstrap state in the bucket (it holds no secrets).
aws s3 cp terraform.tfstate "s3://${bucket}/bootstrap/terraform.tfstate" \
  --sse aws:kms --sse-kms-key-id alias/wedding-tofu-state
echo
tofu output
echo "Done. Copy the outputs above into the bootstrap ticket."
