terraform {
  required_version = ">= 1.11.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.19, < 7.0"
    }
  }
}

variable "region" { type = string }
variable "vpc_id" { type = string }
variable "private_subnets" {
  type = set(string)
  validation {
    condition     = length(var.private_subnets) >= 2
    error_message = "Use private subnets in at least two availability zones."
  }
}
variable "cluster_version" { type = string }
variable "runner_security_group" { type = string }
variable "deploy_role_arn" { type = string }
variable "name" {
  type    = string
  default = "relay"
  validation {
    condition     = can(regex("^[a-z][a-z0-9]{2,19}$", var.name))
    error_message = "Use 3 to 20 lowercase alphanumeric characters, starting with a letter."
  }
}
variable "redis_auth" {
  type      = string
  sensitive = true
  ephemeral = true
}
variable "redis_auth_version" {
  type    = number
  default = 1
}
variable "model_arns" {
  type    = set(string)
  default = []
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Service = var.name, ManagedBy = "terraform" }
  }
}

resource "aws_ecr_repository" "app" {
  name                 = var.name
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration { scan_on_push = true }
}

resource "aws_iam_role" "eks" {
  for_each    = { cluster = "eks.amazonaws.com", nodes = "ec2.amazonaws.com" }
  name_prefix = "${var.name}-${each.key}-"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Action = "sts:AssumeRole", Effect = "Allow", Principal = { Service = each.value } }]
  })
}

resource "aws_iam_role_policy_attachment" "eks" {
  for_each = {
    AmazonEKSClusterPolicy             = "cluster"
    AmazonEKSWorkerNodePolicy          = "nodes"
    AmazonEKS_CNI_Policy               = "nodes"
    AmazonEC2ContainerRegistryPullOnly = "nodes"
  }
  role       = aws_iam_role.eks[each.value].name
  policy_arn = "arn:aws:iam::aws:policy/${each.key}"
}

resource "aws_eks_cluster" "app" {
  name     = var.name
  version  = var.cluster_version
  role_arn = aws_iam_role.eks["cluster"].arn
  access_config { authentication_mode = "API" }
  vpc_config {
    subnet_ids              = var.private_subnets
    endpoint_private_access = true
    endpoint_public_access  = false
  }
  enabled_cluster_log_types = ["api", "audit", "authenticator"]
  depends_on                = [aws_iam_role_policy_attachment.eks]
}

resource "aws_vpc_security_group_ingress_rule" "runner" {
  security_group_id            = aws_eks_cluster.app.vpc_config[0].cluster_security_group_id
  referenced_security_group_id = var.runner_security_group
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_eks_access_entry" "delivery" {
  cluster_name  = aws_eks_cluster.app.name
  principal_arn = var.deploy_role_arn
}

resource "aws_eks_access_policy_association" "delivery" {
  cluster_name  = aws_eks_cluster.app.name
  principal_arn = aws_eks_access_entry.delivery.principal_arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSEditPolicy"
  access_scope {
    type       = "namespace"
    namespaces = ["relay"]
  }
}

resource "aws_eks_node_group" "workers" {
  cluster_name    = aws_eks_cluster.app.name
  node_group_name = "workloads"
  node_role_arn   = aws_iam_role.eks["nodes"].arn
  subnet_ids      = var.private_subnets
  instance_types  = ["m6i.large"]
  scaling_config {
    desired_size = 2
    min_size     = 2
    max_size     = 5
  }
  depends_on = [aws_iam_role_policy_attachment.eks]
}

resource "aws_security_group" "data" {
  name_prefix = "${var.name}-data-"
  vpc_id      = var.vpc_id
}

resource "aws_vpc_security_group_ingress_rule" "data" {
  for_each                     = { postgres = 5432, redis = 6379 }
  security_group_id            = aws_security_group.data.id
  referenced_security_group_id = aws_eks_cluster.app.vpc_config[0].cluster_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = each.value
  to_port                      = each.value
}

resource "aws_db_subnet_group" "app" {
  name       = var.name
  subnet_ids = var.private_subnets
}

resource "aws_rds_cluster" "app" {
  cluster_identifier          = var.name
  engine                      = "aurora-postgresql"
  database_name               = "relay"
  master_username             = "clusteradmin"
  manage_master_user_password = true
  db_subnet_group_name        = aws_db_subnet_group.app.name
  vpc_security_group_ids      = [aws_security_group.data.id]
  storage_encrypted           = true
  deletion_protection         = true
  backup_retention_period     = 7
  final_snapshot_identifier   = "${var.name}-final"
}

resource "aws_rds_cluster_instance" "app" {
  count               = 2
  identifier          = "${var.name}-${count.index}"
  cluster_identifier  = aws_rds_cluster.app.id
  engine              = aws_rds_cluster.app.engine
  instance_class      = "db.r6g.large"
  publicly_accessible = false
}

resource "aws_elasticache_subnet_group" "app" {
  name       = var.name
  subnet_ids = var.private_subnets
}

resource "aws_elasticache_replication_group" "quota" {
  replication_group_id       = var.name
  description                = "Per-tenant tool quotas"
  engine                     = "redis"
  engine_version             = "7.1"
  node_type                  = "cache.t4g.small"
  num_cache_clusters         = 2
  automatic_failover_enabled = true
  multi_az_enabled           = true
  subnet_group_name          = aws_elasticache_subnet_group.app.name
  security_group_ids         = [aws_security_group.data.id]
  at_rest_encryption_enabled = true
  transit_encryption_enabled = true
  auth_token_wo              = var.redis_auth
  auth_token_wo_version      = var.redis_auth_version
  auth_token_update_strategy = "SET"
}

output "cluster_name" { value = aws_eks_cluster.app.name }
output "repository" { value = aws_ecr_repository.app.repository_url }
output "postgres_host" { value = aws_rds_cluster.app.endpoint }
output "redis_host" { value = aws_elasticache_replication_group.quota.primary_endpoint_address }
