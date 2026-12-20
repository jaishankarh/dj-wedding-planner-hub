# Security baseline

**What it does:** gathers the security controls of Spec 0.2 (#6) that aren't a feature of their own, so a Tech Deputy can see in one place what protects the families' data and who can reach it. Decisions: [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md) (security baseline), [ADR-005](../../adr/005-guest-uploads-and-id-security.md) (ID Proofs), [ADR-023](../../adr/023-per-guest-diet-access-needs-and-health-notes.md) (Health Notes), [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md) (provider-neutral interfaces), [ADR-027](../../adr/027-infrastructure-as-code-with-opentofu.md) (all of it is OpenTofu code).

Other Spec 0.2 tickets add their own sections to this page.

## Keys

Ticket #158. ID Proofs and Health Notes each have their **own KMS key** per Environment, so use of either can be controlled and audited (CloudTrail) apart from everything else, and a backup of the database holds Health Notes only as sealed bytes.

| Key (alias) | Purpose (encryption context `purpose`) | Used by |
| :-- | :-- | :-- |
| `alias/wedding-<env>-id-proofs` | `id_proofs` | ID Proof files in the private bucket (S3 SSE-KMS through the storage purpose), and sealed bytes (Spec 9.1) |
| `alias/wedding-<env>-health-notes` | `health_notes` | Health Notes sealed in the database (Spec 2.4) |

Both keys rotate their material yearly (`enable_key_rotation`) and wait 30 days before deletion. The private bucket keeps its own, separate key for everything else stored there.

### Who can use the keys

The key policies (`infra/modules/keys/main.tf`) are the only grant of use. The account root is named for administration only, so IAM policies can manage the keys but no IAM policy anywhere can grant use of one:

| Principal | On each key |
| :-- | :-- |
| API role (`wedding-<env>-api`) | `kms:Encrypt`, `kms:Decrypt`, `kms:GenerateDataKey`, and only when the encryption context's `purpose` is the key's own (`id_proofs` on the ID Proofs key, `health_notes` on the Health Notes key). Its IAM policy says the same (`IdProofsKey`, `HealthNotesKey`). |
| Deploy role (`wedding-github-deploy-<env>`) | Administers: create, describe, tag, rotate, update the policy, enable, disable, schedule deletion. Never encrypt, decrypt, generate data keys, re-encrypt or create grants. |
| Account root (`arn:aws:iam::<account>:root`), so any IAM principal whose IAM policy allows it | Administers only (the same actions as the deploy role), so a lost deploy role can't leave a key unmanageable. Never encrypt, decrypt, generate data keys, re-encrypt or create grants. |
| Plan role (`wedding-github-plan`) | Reads the configuration (`Describe*`, `Get*`, `List*`) so `tofu plan` works. |
| Ops role (`wedding-<env>-ops`), database backup job, everyone else | No use. (Administration only if an IAM policy granted it through the root statement; none does.) The ops role's IAM policy also denies `kms:*` on both keys (`NeverTheDataKeys`). |

Because the ops function and the backup job can't open sealed bytes, a database dump holds Health Notes only sealed; a restored database still works, because only the API, which holds the keys, opens them.

### How code uses them

Through the providers only, never the KMS SDK ([providers](providers.md#sealed-data)):

- **Sealed data:** `app.state.providers.sealed_data.seal(purpose, context, plaintext)` and `.open(purpose, context, sealed)`. Each seal asks KMS for a fresh data key under the purpose's key, with `{"purpose": <purpose>, **context}` as the encryption context, so a sealed Health Note opens only with the same record id it was sealed for.
- **Storage purpose:** `storage.put("private", key, data, purpose="id_proofs")` writes the file with the ID Proofs key (SSE-KMS, `purpose` in the encryption context, no bucket key so every object is its own audited KMS call).

### Settings

The stack writes the keys' ARNs to SSM (`/wedding/<env>/id-proofs-key-arn`, `/wedding/<env>/health-notes-key-arn`; ARNs are not secret). With the AWS storage or sealed data provider the API refuses to start without them.

### Tests

- `infra/modules/keys/tests/test_keys_module.py` (in `tofu-validate`): one key per purpose with rotation on and per-environment aliases; each key policy, evaluated per principal: the API uses a key only with its own purpose, the deploy role and the account root administer but never use, the plan role only reads, and the ops role, a backup role and `*` get nothing; only the API is ever allowed a use action.
- `infra/modules/app/tests/test_app_policies.py`: the API role's IAM policy uses each key only with its purpose and can't manage them; the ops role gets no use of either key.
- `infra/modules/parameters/tests/test_parameters_module.py`: both ARNs are always written, from the keys module.
- `api/tests/test_sealed_data_contract.py` and the storage purpose tests in `api/tests/test_storage_contract.py`: against the fake and KMS/S3 under moto ([providers](providers.md#tests)).

### Known issues

- **Administration goes through IAM too (decided 2026-12-20, #158).** The key policies name the account root for administration only (`AccountAdministersOnly`), so if the deploy role were deleted or renamed, an account administrator could still change a key policy. The cost: anyone with IAM rights to `kms:PutKeyPolicy` on a key could rewrite the policy to give themselves use; CloudTrail records every policy change. Keep key-policy administration out of every role's IAM policy except the deploy roles'.
- **Not yet applied to AWS.** Checked by `tofu validate` and the HCL tests only; read the first plan comment and the first staging apply.
- Nothing uses the keys yet: Health Notes (Spec 2.4) and ID Proof uploads (Spec 9.1) do.
