# AWS 部署

Terraform 管理私有 EKS、托管节点组、ECR、Aurora PostgreSQL、ElastiCache Redis 和访问策略。Helm 部署同一镜像的 Web、worker 与迁移 Job。网络、身份和运行时秘密由环境所有者提供。下列静态检查不会部署资源：

```sh
terraform -chdir=infra/terraform fmt -check
terraform -chdir=infra/terraform init -backend=false -input=false
terraform -chdir=infra/terraform validate
helm lint infra/k8s
helm template relay infra/k8s --set ingress.enabled=true
```

## 首次部署前

1. 准备美国商业区域的 VPC、跨至少两个可用区的私有子网、DNS 和 NAT 或所需的 VPC endpoints。使用能访问私有 EKS API 的专用 runner 和管理环境。集群用独立的管理身份创建，不要让发布角色创建集群。
2. 按 `infra/terraform/main.tf` 设置 `region`、`vpc_id`、`private_subnets`、`cluster_version`、`runner_security_group`、`deploy_role_arn`。从秘密管理系统注入临时变量 `TF_VAR_redis_auth`，轮换时同步递增 `redis_auth_version`。若需模型权限，提供明确的 `model_arns` 列表，包含所选推理配置及允许的基础模型。默认不授权模型调用。
3. 使用隔离的加密、带锁远端状态后端，重新初始化后先审查 `terraform plan`。只有在确认账号、费用和资源范围后才由管理者应用。默认两台工作节点、两台数据库实例、两个缓存节点会产生持续费用。数据库开启删除保护，销毁前需另行审核快照和保留策略。
4. 管理者建立 `relay` namespace、受信任的 HTTPS Ingress 控制器及 `relay-tls` 证书，配置 DNS。默认发布脚本使用 `nginx` IngressClass，入口必须覆盖来自客户端的转发头。配置网络策略，仅允许入口访问 Web，限制 worker 出网。不要把不受信任的工作负载放进同一节点安全组。
5. 为 `relay` 数据库创建应用角色并授予应用 schema 的迁移与读写权限，不把集群管理员身份交给 Pod。使用外部秘密管理流程在命名空间提供 `relay-runtime` Secret，键为 `DJANGO_SECRET_KEY`、`PGHOST`、`PGDATABASE`、`PGUSER`、`PGPASSWORD`、`REDIS_URL`。使用 Terraform 输出的写端点，Redis URL 必须使用 `rediss` 和经过 URL 编码的认证值。可选项见[运行说明](runtime.md)。不要把真实值放入仓库、镜像或 Helm values。

## 发布与回退

GitHub 环境 `production` 配置审批人和主分支限制。OIDC 发布角色只允许指定仓库的该环境，授予目标 ECR 的推送、登录及 `eks:DescribeCluster`。Terraform 仅为其添加 `relay` 命名空间编辑权限。专用临时 runner 需有 `relay-private` 标签、AWS CLI、Docker、kubectl 与 Helm 3。不要让不受信任的 PR 运行在该 runner 上。

设置环境变量 `DEPLOY_ROLE_ARN`、`AWS_REGION`、`EKS_CLUSTER`、`ECR_REPOSITORY`（完整仓库地址，不含标签）和 `RELAY_HOST`（仅域名）。在仓库规则中把 `governance` 与 `infrastructure` 设为必需检查；工作流本身不能强制分支保护。主分支手动触发 Delivery，检查通过并获环境批准后才执行 `scripts/deploy.sh`。该脚本不运行 Terraform。

首次部署后，通过受控终端创建 Django 用户并绑定租户，例如：

```sh
kubectl -n relay exec -it deploy/relay-web -- python manage.py createsuperuser
kubectl -n relay exec deploy/relay-web -- python manage.py enroll "$REVIEWER" "$TENANT" --review
kubectl -n relay get deployments,jobs
```

`REVIEWER` 对应已创建的用户名。日常成员应使用非管理员账号；`enroll` 默认允许编辑，`--read-only --review` 可单独授予审核权。运行一次离线示例，检查 HTTPS 登录、测试、批准、下载和回执。启用模型后另行验证模型权限、调用和费用。

应用失败可用 `helm -n relay history relay` 检查版本，再回滚到审核过的兼容版本。发布脚本的 `--atomic` 不会回滚数据库迁移；不兼容的迁移需另行制定备份和恢复计划。静态验证、镜像构建、云上发布和真实模型调用是不同的验收步骤。
