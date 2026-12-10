# Jobs for the extraction service (D-0017). A message is a job's ID only, so
# no patient data waits here. A job being read is hidden from other readers for
# a minute; the service gives up on one after 3 tries, and a message read 5
# times goes to the dead-letter queue instead of coming back for ever.

resource "aws_sqs_queue" "extraction_dead" {
  name                      = "${local.name}-extraction-dead"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "extraction" {
  name                       = "${local.name}-extraction"
  visibility_timeout_seconds = 60
  # The backend gives up on a job after 3 minutes; an hour is plenty.
  message_retention_seconds = 3600
  receive_wait_time_seconds = 5
  sqs_managed_sse_enabled   = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.extraction_dead.arn
    maxReceiveCount     = 5
  })
}

# The activity log (D-0018): append-only, with no clinical content. Its time to
# live deletes each entry after ACTIVITY_KEEP_DAYS; point-in-time recovery and
# deletion protection keep it from being lost. The keys match activity/store.py.
resource "aws_dynamodb_table" "activity" {
  name         = "${local.name}-activity"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"
  range_key    = "sk"

  attribute {
    name = "pk"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }
  attribute {
    name = "visit_key"
    type = "S"
  }
  attribute {
    name = "patient_key"
    type = "S"
  }

  global_secondary_index {
    name            = "visit"
    hash_key        = "visit_key"
    range_key       = "sk"
    projection_type = "ALL"
  }
  global_secondary_index {
    name            = "patient"
    hash_key        = "patient_key"
    range_key       = "sk"
    projection_type = "ALL"
  }

  ttl {
    attribute_name = "keep_until"
    enabled        = true
  }

  point_in_time_recovery {
    enabled = true
  }

  deletion_protection_enabled = true
}

# The images the server runs, built and pushed by the deploy workflow. A tag is
# a commit and never changes.
resource "aws_ecr_repository" "images" {
  for_each             = toset(["backend", "extraction", "web"])
  name                 = "${local.name}-${each.key}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "images" {
  for_each   = aws_ecr_repository.images
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 30 images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 30
      }
      action = { type = "expire" }
    }]
  })
}

resource "aws_cloudwatch_log_group" "app" {
  name              = "/opdly/${var.environment}"
  retention_in_days = var.log_days
}
