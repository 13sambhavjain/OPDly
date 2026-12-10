# OPDly on AWS (D-0019): one server running the containers, a managed
# PostgreSQL, and the S3 bucket, SQS queue and DynamoDB table the app uses.
# How to use it: docs/deployment.md.

terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # The state is kept in an S3 bucket made once by hand (docs/deployment.md).
  # It holds the database password and the app's secrets, so the bucket is
  # private and encrypted. Configure with: terraform init -backend-config=backend.hcl
  backend "s3" {}
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project     = "opdly"
      Environment = var.environment
    }
  }
}

data "aws_caller_identity" "current" {}

locals {
  name     = "opdly-${var.environment}"
  account  = data.aws_caller_identity.current.account_id
  registry = "${local.account}.dkr.ecr.${var.region}.amazonaws.com"
  # The app's settings and secrets in SSM Parameter Store, read at each deploy.
  param_path = "/opdly/${var.environment}"
}
