# The server: one EC2 instance running the containers in deploy/compose.yaml,
# with a fixed address the domain points at (D-0019). There is no SSH: it is
# reached through SSM Session Manager, and deploys arrive as SSM commands.

data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

data "aws_iam_policy_document" "server_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "server" {
  name               = "${local.name}-server"
  assume_role_policy = data.aws_iam_policy_document.server_assume.json
}

# Session Manager and SSM commands.
resource "aws_iam_role_policy_attachment" "server_ssm" {
  role       = aws_iam_role.server.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

# What the app may do, and nothing more. The activity log can be added to and
# read, never changed or deleted (D-0018).
data "aws_iam_policy_document" "server" {
  statement {
    sid       = "Scans"
    actions   = ["s3:PutObject", "s3:GetObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.scans.arn}/clinics/*"]
  }
  statement {
    # Without it, S3 answers a missing file with 403 rather than 404, and the
    # backend couldn't tell an upload that never arrived from an error.
    sid       = "ScansList"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.scans.arn]
  }
  statement {
    sid       = "Releases"
    actions   = ["s3:GetObject", "s3:ListBucket"]
    resources = [aws_s3_bucket.releases.arn, "${aws_s3_bucket.releases.arn}/*"]
  }
  statement {
    sid = "Jobs"
    actions = [
      "sqs:SendMessage",
      "sqs:ReceiveMessage",
      "sqs:DeleteMessage",
      "sqs:GetQueueUrl",
      "sqs:GetQueueAttributes",
    ]
    resources = [aws_sqs_queue.extraction.arn]
  }
  statement {
    sid       = "ActivityLog"
    actions   = ["dynamodb:PutItem", "dynamodb:Query"]
    resources = [aws_dynamodb_table.activity.arn, "${aws_dynamodb_table.activity.arn}/index/*"]
  }
  statement {
    sid       = "Settings"
    actions   = ["ssm:GetParametersByPath", "ssm:GetParameters"]
    resources = ["arn:aws:ssm:${var.region}:${local.account}:parameter${local.param_path}", "arn:aws:ssm:${var.region}:${local.account}:parameter${local.param_path}/*"]
  }
  statement {
    sid       = "ImagesLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    sid       = "Images"
    actions   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"]
    resources = [for repo in aws_ecr_repository.images : repo.arn]
  }
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.app.arn}:*"]
  }
}

resource "aws_iam_role_policy" "server" {
  name   = "opdly"
  role   = aws_iam_role.server.id
  policy = data.aws_iam_policy_document.server.json
}

resource "aws_iam_instance_profile" "server" {
  name = "${local.name}-server"
  role = aws_iam_role.server.name
}

resource "aws_instance" "server" {
  ami                    = nonsensitive(data.aws_ssm_parameter.al2023.value)
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.public[0].id
  vpc_security_group_ids = [aws_security_group.app.id]
  iam_instance_profile   = aws_iam_instance_profile.server.name

  user_data = templatefile("${path.module}/server-setup.sh.tftpl", {
    compose_url = (
      var.compose_version == "latest"
      ? "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-x86_64"
      : "https://github.com/docker/compose/releases/download/${var.compose_version}/docker-compose-linux-x86_64"
    )
    instance_env = join("\n", [
      "REGISTRY=${local.registry}",
      "IMAGES=${local.registry}/${local.name}",
      "AWS_REGION=${var.region}",
      "LOG_GROUP=${aws_cloudwatch_log_group.app.name}",
      "PARAM_PATH=${local.param_path}",
      "SITE_ADDRESS=${var.domain_name}",
      "ACME_EMAIL=${var.acme_email}",
    ])
  })

  # Containers reach the instance's credentials too: they are one hop further.
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 20
    encrypted   = true
  }

  # A newer Amazon Linux or a changed setup script would replace the server.
  # Nothing on it is the only copy of anything, but replacing it needs a deploy
  # straight after, so it is done on purpose: terraform apply -replace=aws_instance.server
  lifecycle {
    ignore_changes = [ami, user_data]
  }

  tags = { Name = local.name }
}

resource "aws_eip" "server" {
  domain   = "vpc"
  instance = aws_instance.server.id
  tags     = { Name = local.name }
}

# AWS moves the server to healthy hardware if the hardware under it fails.
resource "aws_cloudwatch_metric_alarm" "server_recover" {
  alarm_name          = "${local.name}-server-recover"
  alarm_description   = "The hardware under the server failed: AWS recovers it."
  namespace           = "AWS/EC2"
  metric_name         = "StatusCheckFailed_System"
  dimensions          = { InstanceId = aws_instance.server.id }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 2
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  alarm_actions       = concat(["arn:aws:automate:${var.region}:ec2:recover"], local.alert_topics)
}
