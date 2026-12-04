# Bootstrap: Remote Terraform State & GitHub Actions OIDC

Before Terraform can run with remote state and GitHub Actions can authenticate via OIDC (without long-lived keys), run the one-time bootstrap script from PowerShell:

```powershell
# 1. Sign in to both CLIs
aws configure
az login

# 2. Run bootstrap
cd infra/bootstrap
.\bootstrap.ps1 -GitHubRepo "canakbs/multi-cloud-term-project"
```

What this script creates:
- **AWS**: Versioned, encrypted, private S3 bucket for `infra/aws` Terraform remote state + GitHub OIDC Identity Provider + IAM Role (`notarsiv-github-actions-deploy`) trusting only `main` and `pull_request` of your repo.
- **Azure**: Resource Group (`rg-notarsiv-tfstate`), Storage Account, and Blob Container (`tfstate`) for `infra/azure` Terraform remote state + Entra ID App Registration with Federated Identity Credentials for GitHub Actions OIDC.

After bootstrap finishes, you can delete the temporary AWS `terraform-bootstrap` IAM access key — all subsequent Terraform runs in GitHub Actions use short-lived OIDC tokens.
