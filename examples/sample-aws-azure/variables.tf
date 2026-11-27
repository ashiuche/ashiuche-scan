variable "dev_version" {
  type    = string
  default = "1.33"
}

variable "cluster_role_arn" {
  type = string
}

variable "subnet_ids" {
  type = list(string)
}

variable "launch_template_id" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "resource_group_name" {
  type = string
}
