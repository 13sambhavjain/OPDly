# PostgreSQL holds all clinical data (D-0006), so it is AWS's managed one:
# encrypted at rest, backed up every day with restores to any minute in the
# last db_backup_days, and protected from being deleted by mistake.

resource "random_password" "database" {
  length  = 32
  special = false
}

resource "aws_db_subnet_group" "main" {
  name       = local.name
  subnet_ids = aws_subnet.database[*].id
}

resource "aws_db_parameter_group" "main" {
  name   = local.name
  family = "postgres17"

  # Connections only over TLS.
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }
}

resource "aws_db_instance" "main" {
  identifier     = local.name
  engine         = "postgres"
  engine_version = "17"
  instance_class = var.db_instance_class

  allocated_storage     = var.db_storage_gb
  max_allocated_storage = var.db_storage_gb * 10
  storage_type          = "gp3"
  storage_encrypted     = true

  db_name  = "opdly"
  username = "opdly"
  password = random_password.database.result

  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [aws_security_group.database.id]
  parameter_group_name   = aws_db_parameter_group.main.name
  publicly_accessible    = false
  multi_az               = false

  backup_retention_period = var.db_backup_days
  # 02:00–03:00 and Sunday 03:00–04:00 in India, outside OPD hours.
  backup_window              = "20:30-21:30"
  maintenance_window         = "sat:21:30-sat:22:30"
  auto_minor_version_upgrade = true
  copy_tags_to_snapshot      = true

  deletion_protection       = true
  skip_final_snapshot       = false
  final_snapshot_identifier = "${local.name}-final"
}
