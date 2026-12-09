# Керована SQL-база (Lab 1, завдання 2–3): Amazon RDS for MySQL 8.4
# - лише в ізольованих приватних підмережах, без публічної адреси;
# - пароль генерує і зберігає сам RDS у Secrets Manager (manage_master_user_password),
#   тому він не з'являється ні в коді, ні в tfvars, ні в state у відкритому вигляді.

resource "aws_db_subnet_group" "main" {
  name       = "${local.name}-db-subnets"
  subnet_ids = aws_subnet.db[*].id
}

resource "aws_db_parameter_group" "mysql" {
  name   = "${local.name}-mysql84"
  family = "mysql8.4"

  # дозволяє створювати тригери/процедури з db/02_routines.sql при увімкненому binlog
  parameter {
    name  = "log_bin_trust_function_creators"
    value = "1"
  }
}

resource "aws_db_instance" "main" {
  identifier     = "${local.name}-mysql"
  engine         = "mysql"
  engine_version = "8.4"
  instance_class = "db.t4g.micro"

  allocated_storage = 20
  storage_type      = "gp3"
  storage_encrypted = true

  db_name                     = "kindergartens"
  username                    = "admin"
  manage_master_user_password = true

  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [aws_security_group.db.id]
  parameter_group_name   = aws_db_parameter_group.mysql.name
  publicly_accessible    = false
  multi_az               = false # економія; див. docs/THEORY.md, питання 21

  backup_retention_period = 1 # автоматичні бекапи + point-in-time recovery за останню добу
  skip_final_snapshot     = true
  deletion_protection     = false
  apply_immediately       = true
}
