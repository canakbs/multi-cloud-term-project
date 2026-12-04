<#
.SYNOPSIS
    Bootstraps remote Terraform state backends and GitHub Actions OIDC identities on AWS and Azure.

.EXAMPLE
    .\bootstrap.ps1 -GitHubRepo "username/notarsiv-multicloud" -AwsRegion "eu-central-1" -AzureLocation "westeurope"
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$GitHubRepo,

    [string]$ProjectName = "notarsiv",
    [string]$AwsRegion = "eu-central-1",
    [string]$AzureLocation = "westeurope"
)

$ErrorActionPreference = "Stop"

Write-Host "=== Bootstrapping Multi-Cloud Remote State & GitHub OIDC for $GitHubRepo ===" -ForegroundColor Cyan

# ---------------------------------------------------------------------------
# 1. AWS Remote State Bucket + GitHub OIDC Role
# ---------------------------------------------------------------------------
Write-Host "`n[1/2] Configuring AWS remote state and GitHub Actions OIDC..." -ForegroundColor Yellow

$AwsAccountId = (aws sts get-caller-identity --query Account --output text).Trim()
if (-not $AwsAccountId) { throw "AWS CLI is not authenticated. Run 'aws configure' first." }

$AwsStateBucket = "$ProjectName-tfstate-$AwsAccountId-$AwsRegion"
Write-Host "  AWS Account: $AwsAccountId"
Write-Host "  State Bucket: $AwsStateBucket"

$bucketExists = $true
try {
    aws s3api head-bucket --bucket $AwsStateBucket 2>$null
    if ($LASTEXITCODE -ne 0) { $bucketExists = $false }
} catch {
    $bucketExists = $false
}

if (-not $bucketExists) {
    if ($AwsRegion -eq "us-east-1") {
        aws s3api create-bucket --bucket $AwsStateBucket --region $AwsRegion
    } else {
        aws s3api create-bucket --bucket $AwsStateBucket --region $AwsRegion `
            --create-bucket-configuration LocationConstraint=$AwsRegion
    }
}

aws s3api put-public-access-block --bucket $AwsStateBucket --public-access-block-configuration `
    "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true"

aws s3api put-bucket-versioning --bucket $AwsStateBucket --versioning-configuration Status=Enabled

aws s3api put-bucket-encryption --bucket $AwsStateBucket --server-side-encryption-configuration `
    '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'

# Create GitHub OIDC provider if missing
$OidcArn = "arn:aws:iam::${AwsAccountId}:oidc-provider/token.actions.githubusercontent.com"
aws iam get-open-id-connect-provider --open-id-connect-provider-arn $OidcArn 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    aws iam create-open-id-connect-provider `
        --url "https://token.actions.githubusercontent.com" `
        --client-id-list "sts.amazonaws.com" `
        --thumbprint-list "6938fd4d98bab03faadb97b34396831e3780aea1" "1c58a3a8518e8759bf075b76b750d4f2df264fcd" | Out-Null
    Write-Host "  Created AWS GitHub OIDC provider."
} else {
    Write-Host "  AWS GitHub OIDC provider already exists."
}

$AwsRoleName = "$ProjectName-github-actions-deploy"
$TrustPolicy = @{
    Version   = "2012-10-17"
    Statement = @(
        @{
            Effect    = "Allow"
            Principal = @{ Federated = $OidcArn }
            Action    = "sts:AssumeRoleWithWebIdentity"
            Condition = @{
                StringEquals = @{
                    "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
                }
                StringLike   = @{
                    "token.actions.githubusercontent.com:sub" = @(
                        "repo:${GitHubRepo}:ref:refs/heads/main",
                        "repo:${GitHubRepo}:pull_request"
                    )
                }
            }
        }
    )
} | ConvertTo-Json -Depth 10 -Compress

$TrustFile = [System.IO.Path]::GetTempFileName()
Set-Content -Path $TrustFile -Value $TrustPolicy -Encoding utf8NoBOM

aws iam get-role --role-name $AwsRoleName 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    aws iam create-role --role-name $AwsRoleName --assume-role-policy-document "file://$TrustFile" | Out-Null
    Write-Host "  Created IAM role $AwsRoleName."
} else {
    aws iam update-assume-role-policy --role-name $AwsRoleName --policy-document "file://$TrustFile" | Out-Null
    Write-Host "  Updated trust policy on IAM role $AwsRoleName."
}
Remove-Item $TrustFile -Force

# Attach scoped policy for Terraform state + S3, DynamoDB, Lambda, IAM, Secrets Manager, Logs
$DeployPolicy = @{
    Version   = "2012-10-17"
    Statement = @(
        @{
            Sid      = "TerraformStateAccess"
            Effect   = "Allow"
            Action   = @("s3:ListBucket", "s3:GetObject", "s3:PutObject", "s3:DeleteObject")
            Resource = @("arn:aws:s3:::$AwsStateBucket", "arn:aws:s3:::$AwsStateBucket/*")
        },
        @{
            Sid      = "ManageProjectResources"
            Effect   = "Allow"
            Action   = @(
                "s3:*",
                "dynamodb:*",
                "lambda:*",
                "iam:*",
                "logs:*",
                "secretsmanager:*"
            )
            Resource = "*"
        }
    )
} | ConvertTo-Json -Depth 10 -Compress

$PolicyFile = [System.IO.Path]::GetTempFileName()
Set-Content -Path $PolicyFile -Value $DeployPolicy -Encoding utf8NoBOM
aws iam put-role-policy --role-name $AwsRoleName --policy-name "$ProjectName-terraform-deploy" `
    --policy-document "file://$PolicyFile" | Out-Null
Remove-Item $PolicyFile -Force

$AwsRoleArn = "arn:aws:iam::${AwsAccountId}:role/${AwsRoleName}"

# ---------------------------------------------------------------------------
# 2. Azure Remote State Storage + GitHub OIDC App Registration
# ---------------------------------------------------------------------------
Write-Host "`n[2/2] Configuring Azure remote state and GitHub Actions OIDC..." -ForegroundColor Yellow

$AzAccount = az account show --output json | ConvertFrom-Json
if (-not $AzAccount) { throw "Azure CLI is not authenticated. Run 'az login' first." }

$AzSubId = $AzAccount.id
$AzTenantId = $AzAccount.tenantId
$AzStateRg = "rg-$ProjectName-tfstate"
$SubHash = ($AzSubId -replace "-", "").Substring(0, 8).ToLower()
$AzStateSa = "${ProjectName}tfst${SubHash}"
$AzStateContainer = "tfstate"

Write-Host "  Azure Subscription: $AzSubId"
Write-Host "  Azure Tenant: $AzTenantId"
Write-Host "  State Storage Account: $AzStateSa"

az group create --name $AzStateRg --location $AzureLocation --output none
az storage account create `
    --name $AzStateSa `
    --resource-group $AzStateRg `
    --location $AzureLocation `
    --sku Standard_LRS `
    --min-tls-version TLS1_2 `
    --allow-blob-public-access false `
    --output none

az storage container create `
    --name $AzStateContainer `
    --account-name $AzStateSa `
    --auth-mode login `
    --output none

$GhAppName = "$ProjectName-github-actions-oidc"
$ExistingApp = az ad app list --display-name $GhAppName --query "[0]" --output json | ConvertFrom-Json
if (-not $ExistingApp) {
    $GhAppId = (az ad app create --display-name $GhAppName --query appId --output tsv).Trim()
    az ad sp create --id $GhAppId --output none
    Write-Host "  Created Entra ID app for GitHub Actions OIDC: $GhAppId"
} else {
    $GhAppId = $ExistingApp.appId
    Write-Host "  Using existing Entra ID app for GitHub Actions OIDC: $GhAppId"
}

$GhSpObjectId = (az ad sp show --id $GhAppId --query id --output tsv).Trim()
$GhAppObjectId = (az ad app show --id $GhAppId --query id --output tsv).Trim()

# Add federated credentials for main branch and pull requests
$Creds = @(
    @{
        name        = "github-main"
        issuer      = "https://token.actions.githubusercontent.com"
        subject     = "repo:${GitHubRepo}:ref:refs/heads/main"
        description = "GitHub Actions deploy on main"
        audiences   = @("api://AzureADTokenExchange")
    },
    @{
        name        = "github-pr"
        issuer      = "https://token.actions.githubusercontent.com"
        subject     = "repo:${GitHubRepo}:pull_request"
        description = "GitHub Actions terraform plan on pull requests"
        audiences   = @("api://AzureADTokenExchange")
    }
)

foreach ($cred in $Creds) {
    $existingCreds = az ad app federated-credential list --id $GhAppObjectId --query "[?name=='$($cred.name)'].name" --output tsv
    if (-not $existingCreds) {
        $credFile = [System.IO.Path]::GetTempFileName()
        ($cred | ConvertTo-Json -Compress) | Set-Content -Path $credFile -Encoding utf8NoBOM
        az ad app federated-credential create --id $GhAppObjectId --parameters $credFile --output none
        Remove-Item $credFile -Force
        Write-Host "  Added federated credential: $($cred.name)"
    }
}

# Grant Contributor + User Access Administrator on subscription (needed for Key Vault RBAC role assignments)
az role assignment create --assignee-object-id $GhSpObjectId --assignee-principal-type ServicePrincipal `
    --role "Contributor" --scope "/subscriptions/$AzSubId" --output none
az role assignment create --assignee-object-id $GhSpObjectId --assignee-principal-type ServicePrincipal `
    --role "User Access Administrator" --scope "/subscriptions/$AzSubId" --output none

$SaId = (az storage account show --name $AzStateSa --resource-group $AzStateRg --query id --output tsv).Trim()
az role assignment create --assignee-object-id $GhSpObjectId --assignee-principal-type ServicePrincipal `
    --role "Storage Blob Data Contributor" --scope $SaId --output none

# Also grant current signed-in user Storage Blob Data Contributor for local terraform runs
$MyObjectId = (az ad signed-in-user show --query id --output tsv).Trim()
if ($MyObjectId) {
    az role assignment create --assignee-object-id $MyObjectId --assignee-principal-type User `
        --role "Storage Blob Data Contributor" --scope $SaId --output none
}

# Register required resource providers
az provider register --namespace Microsoft.App --output none
az provider register --namespace Microsoft.OperationalInsights --output none
az provider register --namespace Microsoft.KeyVault --output none
az provider register --namespace Microsoft.Web --output none

Write-Host "`n=== Bootstrap Complete! Set these GitHub Repository Variables (Settings -> Secrets and variables -> Actions -> Variables) ===" -ForegroundColor Green
Write-Host "AWS_REGION               = $AwsRegion"
Write-Host "AWS_ROLE_ARN             = $AwsRoleArn"
Write-Host "AWS_TFSTATE_BUCKET       = $AwsStateBucket"
Write-Host "AZURE_LOCATION           = $AzureLocation"
Write-Host "AZURE_CLIENT_ID          = $GhAppId"
Write-Host "AZURE_TENANT_ID          = $AzTenantId"
Write-Host "AZURE_SUBSCRIPTION_ID    = $AzSubId"
Write-Host "AZURE_TFSTATE_RG         = $AzStateRg"
Write-Host "AZURE_TFSTATE_SA         = $AzStateSa"
Write-Host "AZURE_TFSTATE_CONTAINER  = $AzStateContainer"
Write-Host "`nAlso set these app variables after creating Entra ID user login app & GA4 property:" -ForegroundColor Cyan
Write-Host "ENTRA_CLIENT_ID          = <Entra ID SPA/API App Client ID>"
Write-Host "ENTRA_TENANT_ID          = common  (or $AzTenantId for single-tenant)"
Write-Host "GA4_MEASUREMENT_ID       = G-XXXXXXXXXX"
