output "resource_group_name" {
  description = "Azure Resource Group name."
  value       = azurerm_resource_group.main.name
}

output "api_url" {
  description = "Public HTTPS URL of the Azure Container Apps backend API."
  value       = "https://${azurerm_container_app.api.ingress[0].fqdn}"
}

output "container_app_name" {
  description = "Azure Container App name."
  value       = azurerm_container_app.api.name
}

output "static_web_app_name" {
  description = "Azure Static Web App resource name."
  value       = azurerm_static_web_app.frontend.name
}

output "static_web_app_url" {
  description = "Public HTTPS URL of the Azure Static Web App frontend."
  value       = "https://${azurerm_static_web_app.frontend.default_host_name}"
}

output "key_vault_name" {
  description = "Azure Key Vault name."
  value       = azurerm_key_vault.main.name
}

output "key_vault_uri" {
  description = "Azure Key Vault URI."
  value       = azurerm_key_vault.main.vault_uri
}
