# Manual steps

Everything below was done by hand, outside Terraform. Each item is listed with the reason it could not be automated.

| Step | Why it is manual |
| --- | --- |
| Azure and AWS account creation, USD 5 budget alerts | Account signup and billing guardrails must be configured before provisioning any cloud resources |
| AWS root account MFA | The AWS root user can only be secured interactively from the AWS Console |
| Temporary IAM user `terraform-bootstrap` with an access key | Needed once to bootstrap remote state and OIDC on AWS; the access key is deleted once GitHub Actions uses OIDC |
| Terraform remote state storage & GitHub OIDC (`infra/bootstrap/bootstrap.ps1`) | The remote state backends (AWS S3 bucket + Azure Storage Account) and GitHub OIDC trust must exist before Terraform runs |
| Microsoft Entra ID App Registration (user sign-in SPA + API scope) | Created once in the Entra ID portal to configure the SPA redirect URI and `access_as_user` scope without granting tenant-wide Graph write permissions to CI |
| Google Analytics 4 (GA4) property creation | GA4 is an external SaaS analytics platform outside Azure and AWS Terraform providers |
| GitHub Repository Variables (`vars.*`) & public GHCR package visibility | One-time repository settings linking GitHub Actions to the OIDC role, Entra ID client ID, and GA4 Measurement ID (no secrets are stored in GitHub) |
