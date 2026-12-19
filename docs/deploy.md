# AWS deployment

Terraform defines a private EKS cluster, managed node groups, ECR, Aurora PostgreSQL, ElastiCache Redis, and access policies. Helm deploys the web service, workers, and migration job with the same image. The environment owner provides networking, identities, and runtime secrets. The following static checks do not deploy resources:

```sh
terraform -chdir=infra/terraform fmt -check
terraform -chdir=infra/terraform init -backend=false -input=false
terraform -chdir=infra/terraform validate
helm lint infra/k8s
helm template relay infra/k8s --set ingress.enabled=true
```

## Before the first deployment

1. Prepare a VPC in a US commercial region, private subnets in at least two availability zones, DNS, and NAT or the required VPC endpoints. Use a dedicated runner and management environment that can reach the private EKS API. Create the cluster with a separate administrative identity, not the delivery role.
2. Set `region`, `vpc_id`, `private_subnets`, `cluster_version`, `runner_security_group`, and `deploy_role_arn` in `infra/terraform/main.tf`. Inject the temporary variable `TF_VAR_redis_auth` from a secret manager; increment `redis_auth_version` on rotation. If inference is required, provide an explicit `model_arns` list covering the chosen inference profile and permitted foundation models. Model invocation is not authorized by default.
3. Use an isolated, encrypted, locked remote state backend. Reinitialize it, then review `terraform plan`. Only an administrator should apply after confirming the account, cost, and resource scope. The default two worker nodes, two database instances, and two cache nodes incur ongoing costs. Database deletion protection is enabled; review snapshot and retention policies before destroying resources.
4. Have an administrator create the `relay` namespace, a trusted HTTPS ingress controller, and the `relay-tls` certificate, then configure DNS. The default delivery script uses the `nginx` IngressClass. The ingress must overwrite forwarded headers supplied by clients. Configure network policies that restrict web access to the ingress and limit worker egress. Do not place untrusted workloads in the same node security group.
5. Create a database application role with migration and read/write permissions on the application schema. Do not grant administrative cluster credentials to pods. Provision the `relay-runtime` Secret in the namespace through an external secret-management process with keys `DJANGO_SECRET_KEY`, `PGHOST`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`, and `REDIS_URL`. Use the Terraform writer endpoint; the Redis URL must use `rediss` and URL-encoded credentials. See [runtime configuration](runtime.md) for optional settings. Never commit actual secrets to the repository, container image, or Helm values.

## Delivery and rollback

Configure reviewers and main-branch restrictions for the GitHub `production` environment. The OIDC delivery role trusts only that repository and environment and grants target ECR push and login permissions plus `eks:DescribeCluster`. Terraform grants it edit access only to the `relay` namespace. The dedicated ephemeral runner needs the `relay-private` label, AWS CLI, Docker, kubectl, and Helm 3. Never run untrusted pull requests on that runner.

Set environment variables `DEPLOY_ROLE_ARN`, `AWS_REGION`, `EKS_CLUSTER`, `ECR_REPOSITORY` (full repository address without a tag), and `RELAY_HOST` (host name only). Require the `governance` and `infrastructure` checks in repository rules; workflows cannot enforce branch protection by themselves. Manually trigger Delivery on main. It runs `scripts/deploy.sh` only after checks pass and the environment receives approval. The script does not run Terraform.

After the first deployment, use a controlled terminal to create a Django user and enroll the reviewer in a tenant:

```sh
kubectl -n relay exec -it deploy/relay-web -- python manage.py createsuperuser
kubectl -n relay exec deploy/relay-web -- python manage.py enroll "$REVIEWER" "$TENANT" --review
kubectl -n relay get deployments,jobs
```

`REVIEWER` is the created username. Ordinary members should use non-administrative accounts. `enroll` permits editing by default; `--read-only --review` grants review rights separately. Run the offline example and check HTTPS sign-in, tests, approval, downloads, and receipts. After enabling model execution, separately verify permissions, calls, and cost.

If application deployment fails, inspect versions using `helm -n relay history relay` and roll back to a reviewed compatible release. The delivery script's `--atomic` flag does not roll back database migrations. Incompatible migrations require a separate backup and recovery plan. Static validation, image builds, cloud deployment, and live model execution are distinct acceptance steps.
