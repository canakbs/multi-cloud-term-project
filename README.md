# NotArşiv — Multi-Cloud PDF Lecture Notes Archive

## Demo video

- **Screen Recording (8 min 05 sec):** [Watch Demo Video on Google Drive](https://drive.google.com/file/d/1IcQXc5-LzCa3s7adWZoA2aHXgomYcYH1/view?usp=drive_link)


A small web app for keeping PDF lecture notes. You sign in with a Microsoft account (Entra ID), upload a PDF lecture note, and the app stores it in a private AWS S3 bucket, triggers an AWS Lambda function to inspect its page count and size, and records the metadata in AWS DynamoDB.

It is built as a multi-cloud project for a cloud computing course, so the focus is clean cloud architecture, Infrastructure as Code, security (OIDC + Key Vault / Secrets Manager), and low/zero operating cost.

## Architecture

```mermaid
flowchart LR
    User["Student Browser"]

    subgraph Azure["Microsoft Azure (Web, Auth, API, Secrets)"]
        SWA["Azure Static Web Apps\n(React + Vite + GA4)"]
        Entra["Microsoft Entra ID\n(OAuth2 / OIDC JWT)"]
        ACA["Azure Container Apps\n(FastAPI, scales to 0)"]
        KV["Azure Key Vault\n(RBAC + Managed Identity)"]
    end

    subgraph AWS["Amazon Web Services (Storage, DB, Serverless)"]
        S3["Amazon S3\n(Private PDF Bucket)"]
        Lambda["AWS Lambda\n(Python + pypdf)"]
        DDB["Amazon DynamoDB\n(On-Demand Metadata)"]
        SM["AWS Secrets Manager\n(API IAM Credentials)"]
    end

    GA4["Google Analytics 4\n(Custom Events)"]

    User -->|"1. HTTPS"| SWA
    User -->|"2. Sign in (MSAL)"| Entra
    User -.->|"Custom events\n(upload_note, download_note)"| GA4
    SWA -->|"3. REST API + Bearer JWT"| ACA
    ACA -->|"Validate JWKS"| Entra
    ACA -->|"Fetch AWS keys via\nManaged Identity"| KV
    ACA -->|"4. CRUD Metadata"| DDB
    ACA -->|"5. Generate Presigned\nPUT / GET URLs"| S3
    User -->|"6. Direct PDF Upload /\nDownload (Presigned URL)"| S3
    S3 -->|"7. s3:ObjectCreated (.pdf)"| Lambda
    Lambda -->|"8. Read PDF & Update\npage_count, size, sha256"| DDB
    SM -.->|"Synced during CI/CD\nvia OIDC (masked)"| KV
```

## What runs where

| Mandatory Component | Service Used | Cloud | Why this service & cloud |
| --- | --- | --- | --- |
| **Web interface** | Azure Static Web Apps (Free) | Azure | Global HTTPS static hosting with SPA routing at \$0/month |
| **Authentication** | Microsoft Entra ID (App Registration) | Azure | Native Microsoft identity; FastAPI validates RS256 v2.0 JWTs against Entra JWKS |
| **Backend API** | Azure Container Apps (Consumption) | Azure | Serverless container platform with `min_replicas = 0` (scales to zero, free monthly grant) |
| **Object storage** | Amazon S3 (Private bucket) | AWS | Durable object storage with all public access blocked; direct presigned PUT/GET avoids proxying files through the API |
| **Serverless function** | AWS Lambda (`python3.12` + `pypdf`) | AWS | Event-driven directly from `s3:ObjectCreated:*` notifications; automatically counts PDF pages, size, and SHA-256 checksum |
| **Database** | Amazon DynamoDB (`PAY_PER_REQUEST`) | AWS | Serverless NoSQL key-value store (`user_id`, `note_id`) with zero idle cost and sub-second provisioning |
| **Secrets** | Azure Key Vault + AWS Secrets Manager | Azure & AWS | Zero secrets in code, repo, or plain app settings; Container Apps reads AWS credentials from Key Vault using User-Assigned Managed Identity |
| **Analytics** | Google Analytics 4 (`gtag.js`) | Google | Tracks page views plus custom events (`sign_in`, `upload_note`, `download_note`, `edit_note`, `delete_note`) |
| **Infrastructure as Code** | Terraform (`infra/aws`, `infra/azure`) | Both | One independent stack per cloud, remote state on AWS S3 (native lockfile) and Azure Blob Storage |
| **CI/CD** | GitHub Actions with OIDC | GitHub | `pr-check.yml` runs tests, Docker build check, and `terraform plan` on PRs; `deploy.yml` builds & deploys on merge to `main` using short-lived OIDC tokens |

## Local Development (Docker Compose)

You can run the full stack locally (with LocalStack emulating AWS S3 + DynamoDB and a local watcher emulating the S3 → Lambda trigger):

```bash
docker compose up --build
```

- Frontend: http://localhost:5173 (local `AUTH_MODE=dev` enabled strictly in `docker-compose.yml`)
- Backend API: http://localhost:8000/health (OpenAPI docs at http://localhost:8000/docs)

Run unit tests locally:

```bash
# Backend API tests
cd app/api && pip install -r requirements-dev.txt && pytest -v

# AWS Lambda tests
cd app/lambda && pip install -r requirements-dev.txt && PYTHONPATH=. pytest -v

# Frontend typecheck & build
cd app/frontend && npm install && npm run build
```

## Deploying to Azure + AWS

1. **Create budget alerts (\$5)** on both Azure and AWS accounts before provisioning resources.
2. **Bootstrap remote state & GitHub OIDC**:
   ```powershell
   aws configure
   az login
   cd infra/bootstrap
   .\bootstrap.ps1 -GitHubRepo "canakbs/multi-cloud-term-project"
   ```
3. **Create the Entra ID App Registration** (SPA redirect URI + `api://<client-id>/access_as_user` scope) and a **GA4 Web Data Stream**.
4. **Configure GitHub Repository Variables** (`Settings -> Secrets and variables -> Actions -> Variables`) printed by `bootstrap.ps1` plus `ENTRA_CLIENT_ID`, `ENTRA_TENANT_ID`, and `GA4_MEASUREMENT_ID`.
5. **Open a Pull Request** to verify automated tests and `terraform plan` on both clouds via OIDC (`.github/workflows/pr-check.yml`).
6. **Merge to `main`** to trigger `.github/workflows/deploy.yml` (builds & pushes API container to GHCR, applies `infra/aws`, syncs credentials into Azure Key Vault via `infra/azure`, and deploys the frontend to Azure Static Web Apps).
7. **Add the live Static Web App URL** (`https://<app>.azurestaticapps.net`) to the Entra ID App Registration SPA Redirect URIs.
8. **Tear down after demo**: run the manual `.github/workflows/destroy.yml` workflow (typing `DESTROY`) or run `terraform destroy` in `infra/azure` then `infra/aws`.

## Cost

### Monthly Estimate (Student / Demo Traffic)

| Resource | Pricing Tier | Estimated Cost |
| --- | --- | --- |
| Azure Static Web Apps | Free tier | \$0.00 |
| Azure Container Apps (`min_replicas = 0`) | Free monthly grant (180k vCPU-s, 2M req) | \$0.00 |
| Azure Log Analytics | Free up to 5 GB/month | \$0.00 |
| Azure Key Vault | Standard (\$0.03 / 10k ops) | ~\$0.01 |
| Amazon S3 (Private bucket + state bucket) | Free tier / < 50 MB | ~\$0.00 |
| AWS Lambda | Always Free (1M req / 400k GB-s) | \$0.00 |
| Amazon DynamoDB (`PAY_PER_REQUEST`) | Low demo reads/writes | ~\$0.00 |
| AWS Secrets Manager (1 secret) | 30-day free trial (then \$0.40/mo pro-rated) | \$0.00 – \$0.40 |
| **Total Estimated Cost** | | **< \$1.00 / month** |

### Actual Cost Screenshots

**AWS Cost Explorer (`$0.00`):**

![AWS Cost Explorer](docs/images/aws-cost.png)

**Azure Subscription Cost (`$0.00`):**

![Azure Subscription Cost](docs/images/azure-cost.png)

## Manual steps

Everything below was done by hand, outside Terraform (also tracked in [docs/manual-steps.md](docs/manual-steps.md)):

| Step | Why it is manual |
| --- | --- |
| Azure and AWS account creation, USD 5 budget alerts | Account signup and billing guardrails must be configured before provisioning any cloud resources |
| AWS root account MFA | The AWS root user can only be secured interactively from the AWS Console |
| Temporary IAM user `terraform-bootstrap` with an access key | Needed once to bootstrap remote state and OIDC on AWS; the access key is deleted once GitHub Actions uses OIDC |
| Terraform remote state storage & GitHub OIDC (`infra/bootstrap/bootstrap.ps1`) | The remote state backends (AWS S3 bucket + Azure Storage Account) and GitHub OIDC trust must exist before Terraform runs |
| Microsoft Entra ID App Registration (user sign-in SPA + API scope) | Created once in the Entra ID portal to configure the SPA redirect URI and `access_as_user` scope without granting tenant-wide Graph write permissions to CI |
| Google Analytics 4 (GA4) property creation | GA4 is an external SaaS analytics platform outside Azure and AWS Terraform providers |
| GitHub Repository Variables (`vars.*`) & public GHCR package visibility | One-time repository settings linking GitHub Actions to the OIDC role, Entra ID client ID, and GA4 Measurement ID (no secrets are stored in GitHub) |



## Author

Muhammed Can Akbaş, solo project. All parts (application, Terraform, pipelines, documentation) were done by me.
