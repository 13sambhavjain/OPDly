variable "region" {
  description = "AWS region. Mumbai keeps the data in India."
  type        = string
  default     = "ap-south-1"
}

variable "environment" {
  description = "Names this copy of OPDly, e.g. prod or staging."
  type        = string
  default     = "prod"
}

variable "domain_name" {
  description = "Where the clinic opens OPDly, e.g. opd.example.in. Its DNS A record must point at the server's address (an output)."
  type        = string
}

variable "acme_email" {
  description = "Let's Encrypt writes here about the HTTPS certificate, e.g. before it would expire."
  type        = string
}

variable "github_repository" {
  description = "owner/name of the GitHub repository whose deploy workflow may deploy."
  type        = string
  default     = "13sambhavjain/OPDly"
}

variable "github_environment" {
  description = "The GitHub environment the deploy workflow runs in. Only it may deploy here."
  type        = string
  default     = "production"
}

variable "create_github_oidc_provider" {
  description = "Make the account's GitHub sign-in provider. False if the account has one already."
  type        = bool
  default     = true
}

variable "instance_type" {
  description = "The server. 2 GB of memory runs the backend, the extraction service, Caddy and Redis."
  type        = string
  default     = "t3a.small"
}

variable "db_instance_class" {
  description = "The PostgreSQL server."
  type        = string
  default     = "db.t4g.micro"
}

variable "db_storage_gb" {
  description = "PostgreSQL storage to start with. It grows by itself up to ten times this."
  type        = number
  default     = 20
}

variable "db_backup_days" {
  description = "Days of automatic backups, to restore the database to any minute within them."
  type        = number
  default     = 14
}

variable "log_days" {
  description = "Days the servers' logs are kept."
  type        = number
  default     = 30
}

variable "activity_keep_days" {
  description = "Days the activity log keeps an entry (D-0018). At least 365."
  type        = number
  default     = 1095

  validation {
    condition     = var.activity_keep_days >= 365
    error_message = "The activity log must keep entries for at least a year."
  }
}

variable "alert_email" {
  description = "Gets alarms (server down, database filling up) and the monthly budget's warnings. Empty: none."
  type        = string
  default     = ""
}

variable "monthly_budget_usd" {
  description = "Warns alert_email when the month's AWS bill is forecast to pass this."
  type        = number
  default     = 50
}

variable "compose_version" {
  description = "Docker Compose release for the server, e.g. v2.40.0, or latest."
  type        = string
  default     = "latest"
}
