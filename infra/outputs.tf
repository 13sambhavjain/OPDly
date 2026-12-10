output "server_address" {
  description = "Point the domain's DNS A record here."
  value       = aws_eip.server.public_ip
}

output "server_instance_id" {
  description = "For Session Manager: aws ssm start-session --target <this>"
  value       = aws_instance.server.id
}

# The deploy workflow's settings: put these in the GitHub environment's variables.
output "github_environment_variables" {
  description = "Variables for the GitHub environment the deploy workflow runs in."
  value = {
    AWS_REGION          = var.region
    AWS_DEPLOY_ROLE_ARN = aws_iam_role.deploy.arn
    IMAGES              = "${local.registry}/${local.name}"
    RELEASES_BUCKET     = aws_s3_bucket.releases.id
    SERVER_INSTANCE_ID  = aws_instance.server.id
  }
}

output "scans_bucket" {
  value = aws_s3_bucket.scans.id
}

output "activity_table" {
  value = aws_dynamodb_table.activity.name
}

output "log_group" {
  value = aws_cloudwatch_log_group.app.name
}
