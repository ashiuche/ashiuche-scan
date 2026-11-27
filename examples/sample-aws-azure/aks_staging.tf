resource "azurerm_kubernetes_cluster" "staging" {
  name                = "staging-platform"
  location            = "eastus"
  resource_group_name = var.resource_group_name
  dns_prefix          = "staging-platform"
  kubernetes_version  = "1.34"
  sku_tier            = "Standard"

  default_node_pool {
    name       = "system"
    node_count = 1
    vm_size    = "Standard_D2s_v5"
  }

  identity {
    type = "SystemAssigned"
  }
  tags = { owner = "platform", cost_center = "engineering" }
}

resource "azurerm_kubernetes_cluster_node_pool" "staging_jobs" {
  name                  = "jobs"
  kubernetes_cluster_id = azurerm_kubernetes_cluster.staging.id
  vm_size               = "Standard_D2s_v5"
  node_count            = 2
  mode                  = "User"
}
