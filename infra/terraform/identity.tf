resource "aws_eks_addon" "identity" {
  cluster_name = aws_eks_cluster.app.name
  addon_name   = "eks-pod-identity-agent"
  depends_on   = [aws_eks_node_group.workers]
}

resource "aws_iam_role" "worker" {
  count       = length(var.model_arns) > 0 ? 1 : 0
  name_prefix = "${var.name}-worker-"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = ["sts:AssumeRole", "sts:TagSession"]
      Effect    = "Allow"
      Principal = { Service = "pods.eks.amazonaws.com" }
      Condition = { StringEquals = { "aws:RequestTag/kubernetes-namespace" = "relay", "aws:RequestTag/kubernetes-service-account" = "relay-worker" } }
    }]
  })
}

resource "aws_iam_role_policy" "models" {
  count = length(aws_iam_role.worker)
  role  = aws_iam_role.worker[0].id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Action = "bedrock:InvokeModel", Effect = "Allow", Resource = var.model_arns }]
  })
}

resource "aws_eks_pod_identity_association" "worker" {
  count           = length(aws_iam_role.worker)
  cluster_name    = aws_eks_cluster.app.name
  namespace       = "relay"
  service_account = "relay-worker"
  role_arn        = aws_iam_role.worker[0].arn
  depends_on      = [aws_eks_addon.identity]
}
