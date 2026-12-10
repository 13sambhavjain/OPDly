# The backend's and the extraction service's settings and secrets, in SSM
# Parameter Store under /opdly/<environment>/. deploy.sh writes them into the
# server's app.env at each deploy. The secrets are SecureStrings; they are also
# in Terraform's state, which is why the state bucket is private and encrypted.

resource "random_password" "django_secret" {
  length  = 50
  special = false
}

resource "random_password" "extraction_token" {
  length  = 40
  special = false
}

locals {
  secrets = {
    DJANGO_SECRET_KEY        = random_password.django_secret.result
    EXTRACTION_SERVICE_TOKEN = random_password.extraction_token.result
    DATABASE_URL = format(
      "postgres://%s:%s@%s:%d/%s?sslmode=require",
      aws_db_instance.main.username,
      random_password.database.result,
      aws_db_instance.main.address,
      aws_db_instance.main.port,
      aws_db_instance.main.db_name,
    )
  }
  settings = {
    DJANGO_HTTPS = "true"
    # The domain, and the names the server's own containers use for the backend.
    DJANGO_ALLOWED_HOSTS        = "${var.domain_name},backend,localhost"
    DJANGO_CSRF_TRUSTED_ORIGINS = "https://${var.domain_name}"
    # Caddy, in front.
    NUM_PROXIES        = "1"
    OPDLY_AWS_REGION   = var.region
    SCANS_BUCKET       = aws_s3_bucket.scans.id
    EXTRACTION_QUEUE   = aws_sqs_queue.extraction.name
    ACTIVITY_TABLE     = aws_dynamodb_table.activity.name
    ACTIVITY_KEEP_DAYS = tostring(var.activity_keep_days)
  }
}

resource "aws_ssm_parameter" "secrets" {
  for_each = nonsensitive(toset(keys(local.secrets)))
  name     = "${local.param_path}/${each.key}"
  type     = "SecureString"
  value    = local.secrets[each.key]
}

resource "aws_ssm_parameter" "settings" {
  for_each = local.settings
  name     = "${local.param_path}/${each.key}"
  type     = "String"
  value    = each.value
}
