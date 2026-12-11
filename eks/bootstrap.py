from pathlib import Path
import json, zipfile, textwrap

root = Path("/mnt/data/terraform-github-eks-iam")
(root / "iam").mkdir(parents=True, exist_ok=True)
(root / "terraform").mkdir(parents=True, exist_ok=True)
(root / ".github" / "workflows").mkdir(parents=True, exist_ok=True)

trust = {
  "Version": "2012-10-17",
  "Statement": [{
    "Sid": "GitHubActionsFromOneRepositoryAndBranch",
    "Effect": "Allow",
    "Principal": {"Federated": "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com"},
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {"StringEquals": {
      "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
      "token.actions.githubusercontent.com:sub": "repo:YOUR_GITHUB_ORG/YOUR_REPOSITORY:ref:refs/heads/main"
    }}
  }]
}
(root / "iam" / "github-oidc-trust-policy.json").write_text(json.dumps(trust, indent=2))

# Scoped IAM permissions for a Terraform-managed EKS/VPC stack. EC2 describe/create APIs
# that do not support resource-level permissions necessarily use Resource "*".
policy = {
 "Version":"2012-10-17",
 "Statement":[
  {"Sid":"ReadAccountAndRegionMetadata","Effect":"Allow","Action":[
   "sts:GetCallerIdentity","ec2:Describe*","eks:Describe*","eks:List*",
   "iam:GetRole","iam:GetRolePolicy","iam:ListRolePolicies","iam:ListAttachedRolePolicies",
   "iam:ListInstanceProfilesForRole","iam:GetPolicy","iam:GetPolicyVersion",
   "iam:ListOpenIDConnectProviders","iam:GetOpenIDConnectProvider",
   "logs:Describe*","logs:ListTagsForResource"
  ],"Resource":"*"},
  {"Sid":"ManageVpcAndNetworking","Effect":"Allow","Action":[
   "ec2:CreateVpc","ec2:DeleteVpc","ec2:ModifyVpcAttribute","ec2:CreateTags","ec2:DeleteTags",
   "ec2:CreateSubnet","ec2:DeleteSubnet","ec2:ModifySubnetAttribute",
   "ec2:CreateInternetGateway","ec2:AttachInternetGateway","ec2:DetachInternetGateway","ec2:DeleteInternetGateway",
   "ec2:CreateRouteTable","ec2:DeleteRouteTable","ec2:AssociateRouteTable","ec2:DisassociateRouteTable",
   "ec2:CreateRoute","ec2:ReplaceRoute","ec2:DeleteRoute",
   "ec2:AllocateAddress","ec2:ReleaseAddress","ec2:AssociateAddress","ec2:DisassociateAddress",
   "ec2:CreateNatGateway","ec2:DeleteNatGateway",
   "ec2:CreateSecurityGroup","ec2:DeleteSecurityGroup","ec2:AuthorizeSecurityGroupIngress",
   "ec2:AuthorizeSecurityGroupEgress","ec2:RevokeSecurityGroupIngress","ec2:RevokeSecurityGroupEgress",
   "ec2:CreateNetworkAcl","ec2:DeleteNetworkAcl","ec2:CreateNetworkAclEntry","ec2:DeleteNetworkAclEntry",
   "ec2:ReplaceNetworkAclAssociation","ec2:DescribeNetworkAcls"
  ],"Resource":"*","Condition":{"StringEquals":{"aws:RequestedRegion":"us-west-2"}}},
  {"Sid":"ManageEKSClusterAndNodeGroups","Effect":"Allow","Action":[
   "eks:CreateCluster","eks:UpdateClusterConfig","eks:UpdateClusterVersion","eks:DeleteCluster",
   "eks:CreateNodegroup","eks:UpdateNodegroupConfig","eks:UpdateNodegroupVersion","eks:DeleteNodegroup",
   "eks:TagResource","eks:UntagResource","eks:AssociateAccessPolicy","eks:DisassociateAccessPolicy",
   "eks:CreateAccessEntry","eks:DeleteAccessEntry","eks:UpdateAccessEntry"
  ],"Resource":[
   "arn:aws:eks:us-west-2:111122223333:cluster/*",
   "arn:aws:eks:us-west-2:111122223333:nodegroup/*/*/*",
   "arn:aws:eks:us-west-2:111122223333:access-entry/*/*/*"
  ]},
  {"Sid":"CreateAndManageOnlyNamedTerraformRoles","Effect":"Allow","Action":[
   "iam:CreateRole","iam:DeleteRole","iam:UpdateAssumeRolePolicy","iam:TagRole","iam:UntagRole",
   "iam:AttachRolePolicy","iam:DetachRolePolicy","iam:PutRolePolicy","iam:DeleteRolePolicy",
   "iam:CreateInstanceProfile","iam:DeleteInstanceProfile","iam:AddRoleToInstanceProfile",
   "iam:RemoveRoleFromInstanceProfile","iam:PassRole"
  ],"Resource":[
   "arn:aws:iam::111122223333:role/eks-cluster-role-*",
   "arn:aws:iam::111122223333:role/eks-node-role-*"
  ]},
  {"Sid":"PassClusterRoleOnlyToEKS","Effect":"Allow","Action":"iam:PassRole",
   "Resource":"arn:aws:iam::111122223333:role/eks-cluster-role-*",
   "Condition":{"StringEquals":{"iam:PassedToService":"eks.amazonaws.com"}}},
  {"Sid":"PassNodeRoleOnlyToEC2","Effect":"Allow","Action":"iam:PassRole",
   "Resource":"arn:aws:iam::111122223333:role/eks-node-role-*",
   "Condition":{"StringEquals":{"iam:PassedToService":"ec2.amazonaws.com"}}},
  {"Sid":"CreateEKSServiceLinkedRoleIfNeeded","Effect":"Allow","Action":"iam:CreateServiceLinkedRole",
   "Resource":"arn:aws:iam::111122223333:role/aws-service-role/eks.amazonaws.com/AWSServiceRoleForAmazonEKS",
   "Condition":{"StringEquals":{"iam:AWSServiceName":"eks.amazonaws.com"}}},
  {"Sid":"ReadAndWriteOnlyThisTerraformState","Effect":"Allow","Action":"s3:ListBucket",
   "Resource":"arn:aws:s3:::YOUR_TERRAFORM_STATE_BUCKET",
   "Condition":{"StringLike":{"s3:prefix":["eks/prod/terraform.tfstate","eks/prod/terraform.tfstate.tflock"]}}},
  {"Sid":"ReadWriteStateAndManageLockFile","Effect":"Allow","Action":["s3:GetObject","s3:PutObject"],
   "Resource":"arn:aws:s3:::YOUR_TERRAFORM_STATE_BUCKET/eks/prod/terraform.tfstate"},
  {"Sid":"ManageOnlyTerraformStateLock","Effect":"Allow","Action":["s3:GetObject","s3:PutObject","s3:DeleteObject"],
   "Resource":"arn:aws:s3:::YOUR_TERRAFORM_STATE_BUCKET/eks/prod/terraform.tfstate.tflock"}
 ]
}
(root / "iam" / "terraform-execution-permissions.json").write_text(json.dumps(policy, indent=2))

(root / "iam" / "eks-cluster-trust-policy.json").write_text(json.dumps({
 "Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"eks.amazonaws.com"},"Action":"sts:AssumeRole"}]
}, indent=2))
(root / "iam" / "eks-node-trust-policy.json").write_text(json.dumps({
 "Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]
}, indent=2))

backend = '''terraform {
  required_version = ">= 1.9.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }
  backend "s3" {
    bucket       = "YOUR_TERRAFORM_STATE_BUCKET"
    key          = "eks/prod/terraform.tfstate"
    region       = "us-west-2"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.aws_region
  default_tags {
    tags = {
      Project     = var.project
      Environment = var.environment
      ManagedBy   = "Terraform"
    }
  }
}
'''
(root / "terraform" / "versions.tf").write_text(backend)
(root / "terraform" / "variables.tf").write_text('''variable "aws_region" { type = string; default = "us-west-2" }
variable "project" { type = string; default = "platform" }
variable "environment" { type = string; default = "prod" }
variable "cluster_name" { type = string; default = "platform-prod-eks" }
variable "kubernetes_version" { type = string; default = "1.33" }
variable "vpc_cidr" { type = string; default = "10.20.0.0/16" }
variable "public_subnet_cidrs" {
  type = list(string)
  default = ["10.20.0.0/24", "10.20.1.0/24"]
}
variable "private_subnet_cidrs" {
  type = list(string)
  default = ["10.20.10.0/24", "10.20.11.0/24"]
}
variable "node_instance_types" { type = list(string); default = ["t3.medium"] }
variable "node_desired_size" { type = number; default = 2 }
variable "node_min_size" { type = number; default = 1 }
variable "node_max_size" { type = number; default = 4 }
''')
(root / "terraform" / "main.tf").write_text('''data "aws_availability_zones" "available" { state = "available" }

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags = { Name = "${var.project}-${var.environment}-vpc" }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags = { Name = "${var.project}-${var.environment}-igw" }
}

resource "aws_subnet" "public" {
  count                   = length(var.public_subnet_cidrs)
  vpc_id                  = aws_vpc.main.id
  cidr_block              = var.public_subnet_cidrs[count.index]
  availability_zone       = data.aws_availability_zones.available.names[count.index]
  map_public_ip_on_launch = true
  tags = {
    Name = "${var.project}-${var.environment}-public-${count.index + 1}"
    "kubernetes.io/role/elb" = "1"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
  }
}

resource "aws_subnet" "private" {
  count             = length(var.private_subnet_cidrs)
  vpc_id            = aws_vpc.main.id
  cidr_block        = var.private_subnet_cidrs[count.index]
  availability_zone = data.aws_availability_zones.available.names[count.index]
  tags = {
    Name = "${var.project}-${var.environment}-private-${count.index + 1}"
    "kubernetes.io/role/internal-elb" = "1"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route { cidr_block = "0.0.0.0/0"; gateway_id = aws_internet_gateway.main.id }
  tags = { Name = "${var.project}-${var.environment}-public-rt" }
}
resource "aws_route_table_association" "public" {
  count          = length(aws_subnet.public)
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

resource "aws_eip" "nat" {
  count  = length(aws_subnet.public)
  domain = "vpc"
  tags = { Name = "${var.project}-${var.environment}-nat-eip-${count.index + 1}" }
}
resource "aws_nat_gateway" "main" {
  count         = length(aws_subnet.public)
  allocation_id = aws_eip.nat[count.index].id
  subnet_id     = aws_subnet.public[count.index].id
  depends_on    = [aws_internet_gateway.main]
  tags = { Name = "${var.project}-${var.environment}-nat-${count.index + 1}" }
}
resource "aws_route_table" "private" {
  count  = length(aws_subnet.private)
  vpc_id = aws_vpc.main.id
  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.main[count.index].id
  }
  tags = { Name = "${var.project}-${var.environment}-private-rt-${count.index + 1}" }
}
resource "aws_route_table_association" "private" {
  count          = length(aws_subnet.private)
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private[count.index].id
}

resource "aws_security_group" "cluster" {
  name        = "${var.cluster_name}-cluster"
  description = "EKS control plane security group"
  vpc_id      = aws_vpc.main.id
  egress { from_port = 0; to_port = 0; protocol = "-1"; cidr_blocks = ["0.0.0.0/0"] }
  tags = { Name = "${var.cluster_name}-cluster-sg" }
}

resource "aws_iam_role" "cluster" {
  name               = "eks-cluster-role-${var.environment}"
  assume_role_policy = file("${path.module}/../iam/eks-cluster-trust-policy.json")
  tags = { Name = "eks-cluster-role-${var.environment}" }
}
resource "aws_iam_role_policy_attachment" "cluster" {
  role       = aws_iam_role.cluster.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"
}

resource "aws_iam_role" "node" {
  name               = "eks-node-role-${var.environment}"
  assume_role_policy = file("${path.module}/../iam/eks-node-trust-policy.json")
  tags = { Name = "eks-node-role-${var.environment}" }
}
resource "aws_iam_role_policy_attachment" "node_worker" {
  role       = aws_iam_role.node.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy"
}
resource "aws_iam_role_policy_attachment" "node_cni" {
  role       = aws_iam_role.node.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKS_CNI_Policy"
}
resource "aws_iam_role_policy_attachment" "node_ecr" {
  role       = aws_iam_role.node.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly"
}

resource "aws_eks_cluster" "main" {
  name     = var.cluster_name
  role_arn = aws_iam_role.cluster.arn
  version  = var.kubernetes_version
  vpc_config {
    subnet_ids              = aws_subnet.private[*].id
    endpoint_private_access = true
    endpoint_public_access  = true
    security_group_ids      = [aws_security_group.cluster.id]
  }
  depends_on = [aws_iam_role_policy_attachment.cluster]
  tags = { Name = var.cluster_name }
}

resource "aws_eks_access_entry" "terraform_admin" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = aws_iam_role.node.arn
  type          = "EC2_LINUX"
}

resource "aws_eks_node_group" "main" {
  cluster_name    = aws_eks_cluster.main.name
  node_group_name = "${var.cluster_name}-workers"
  node_role_arn   = aws_iam_role.node.arn
  subnet_ids      = aws_subnet.private[*].id
  instance_types  = var.node_instance_types
  scaling_config {
    desired_size = var.node_desired_size
    min_size     = var.node_min_size
    max_size     = var.node_max_size
  }
  depends_on = [
    aws_iam_role_policy_attachment.node_worker,
    aws_iam_role_policy_attachment.node_cni,
    aws_iam_role_policy_attachment.node_ecr
  ]
  tags = { Name = "${var.cluster_name}-workers" }
}
''')
(root / "terraform" / "outputs.tf").write_text('''output "cluster_name" { value = aws_eks_cluster.main.name }
output "cluster_endpoint" { value = aws_eks_cluster.main.endpoint }
output "vpc_id" { value = aws_vpc.main.id }
output "private_subnet_ids" { value = aws_subnet.private[*].id }
''')
workflow = '''name: Terraform EKS

on:
  workflow_dispatch:
  push:
    branches: [main]
    paths: ["terraform/**", "iam/**", ".github/workflows/terraform.yml"]

permissions:
  contents: read
  id-token: write

concurrency:
  group: terraform-eks-prod
  cancel-in-progress: false

jobs:
  plan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Configure AWS credentials using OIDC
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: arn:aws:iam::111122223333:role/terraform-eks-github
          aws-region: us-west-2
      - name: Verify identity
        run: aws sts get-caller-identity
      - uses: hashicorp/setup-terraform@v3
        with:
          terraform_version: 1.10.5
      - name: Terraform format and validate
        working-directory: terraform
        run: |
          terraform fmt -check -recursive
          terraform init -input=false
          terraform validate
      - name: Terraform plan
        working-directory: terraform
        run: terraform plan -input=false -out=tfplan
      # For production, publish the plan as a protected artifact and require
      # an environment approval before a separate apply job.
'''
(root / ".github" / "workflows" / "terraform.yml").write_text(workflow)

readme = r'''# GitHub OIDC + Least-Privilege Terraform Role for EKS

This starter implementation creates an EKS platform stack with Terraform and lets GitHub Actions assume a dedicated AWS role using OIDC. It does **not** use static AWS access keys.

## Scope and important boundaries

Included: VPC, public/private subnets, internet gateway, NAT gateways, route tables, security group, EKS cluster, managed node group, cluster/node IAM roles, and S3 state access.

Not included by default: RDS, ALB controller, EBS CSI driver, external-dns, KMS customer keys, CloudWatch log groups, Route 53, WAF, Secrets Manager, or arbitrary AWS services. Add permissions only when the Terraform configuration actually manages those resources.

There is no universal least-privilege policy for "all AWS". The policy in `iam/terraform-execution-permissions.json` is a scoped starting policy for the included EKS/VPC stack. EC2 networking APIs have uneven resource-level authorization; some read/create APIs require `"Resource": "*"`. Those statements are constrained by region where supported and by role names for IAM. Validate against your exact Terraform plan and AWS CloudTrail before production.

## Architecture

```text
GitHub Actions (main branch)
  | requests GitHub OIDC token (id-token: write)
  v
AWS IAM OIDC provider: token.actions.githubusercontent.com
  | trust policy checks aud + sub
  v
terraform-eks-github (temporary STS credentials)
  | Terraform AWS provider + S3 backend
  +--> VPC / subnets / routes / NAT / security group
  +--> EKS cluster
  +--> EKS managed node group
  +--> narrowly named cluster/node IAM roles
```

Three separate IAM roles matter:

1. `terraform-eks-github`: assumed by GitHub Actions; creates infrastructure.
2. `eks-cluster-role-prod`: assumed by `eks.amazonaws.com`; used by the EKS control plane.
3. `eks-node-role-prod`: assumed by `ec2.amazonaws.com`; used by worker nodes.

The Terraform execution role is **not** the cluster role and is **not** the node role.

## 1. Replace placeholders

In all files, replace:

- `111122223333`: your AWS account ID.
- `YOUR_GITHUB_ORG/YOUR_REPOSITORY`: exact GitHub owner/repository.
- `YOUR_TERRAFORM_STATE_BUCKET`: pre-created, private S3 bucket name.
- `us-west-2`: desired region (keep consistent across IAM policy and Terraform).
- `main`: deployment branch.

The trust policy shown uses the legacy repository/branch subject format. GitHub repositories created on or after 15 July 2026, and repositories that opted into immutable subject claims, may include numeric organization/repository IDs in `sub`. Inspect the actual token claim or GitHub configuration and use the exact subject. If using a GitHub Environment, the subject includes `environment:ENVIRONMENT_NAME`, not the branch form shown here. Restrict the environment to protected branches and require approval.

## 2. Bootstrap prerequisites

Run bootstrap commands from a trusted administrator or platform-bootstrap identity, **not** from the Terraform role being created. This is a one-time bootstrap because the role cannot create itself.

```bash
aws configure sso
aws sso login --profile platform-admin
export AWS_PROFILE=platform-admin
export AWS_REGION=us-west-2
aws sts get-caller-identity
```

Create a dedicated state bucket before enabling the backend. Use a unique globally available name. Enable versioning, block all public access, and enable default encryption:

```bash
aws s3api create-bucket \
  --bucket YOUR_TERRAFORM_STATE_BUCKET \
  --region us-west-2 \
  --create-bucket-configuration LocationConstraint=us-west-2

aws s3api put-public-access-block \
  --bucket YOUR_TERRAFORM_STATE_BUCKET \
  --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

aws s3api put-bucket-versioning \
  --bucket YOUR_TERRAFORM_STATE_BUCKET \
  --versioning-configuration Status=Enabled

aws s3api put-bucket-encryption \
  --bucket YOUR_TERRAFORM_STATE_BUCKET \
  --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
```

If the bucket is created in `us-east-1`, omit `--create-bucket-configuration`. Add a bucket policy enforcing TLS and encryption in a production account.

## 3. Create GitHub OIDC provider

Check whether the provider already exists:

```bash
aws iam list-open-id-connect-providers
```

If absent:

```bash
aws iam create-open-id-connect-provider \
  --url https://token.actions.githubusercontent.com \
  --client-id-list sts.amazonaws.com
```

Do not create duplicate OIDC providers. AWS requires the provider URL and audience to match the GitHub token.

## 4. Create the execution role

Edit `iam/github-oidc-trust-policy.json` and `iam/terraform-execution-permissions.json` first. Then:

```bash
aws iam create-role \
  --role-name terraform-eks-github \
  --description "Terraform EKS deployment from the approved GitHub repository" \
  --assume-role-policy-document file://iam/github-oidc-trust-policy.json \
  --max-session-duration 3600

aws iam put-role-policy \
  --role-name terraform-eks-github \
  --policy-name TerraformEKSScopedPermissions \
  --policy-document file://iam/terraform-execution-permissions.json
```

If the role already exists, update its trust policy and inline policy instead:

```bash
aws iam update-assume-role-policy \
  --role-name terraform-eks-github \
  --policy-document file://iam/github-oidc-trust-policy.json

aws iam put-role-policy \
  --role-name terraform-eks-github \
  --policy-name TerraformEKSScopedPermissions \
  --policy-document file://iam/terraform-execution-permissions.json
```

The policy's `iam:PassRole` permissions are split: cluster role only to `eks.amazonaws.com`, node role only to `ec2.amazonaws.com`. The role creation statements only allow the named role prefixes. The EKS service-linked role permission is limited to `eks.amazonaws.com`.

## 5. Terraform stack

The `terraform/` folder creates:

- one VPC;
- two public and two private subnets across available AZs;
- an internet gateway and public route table;
- one NAT gateway per public subnet and private route tables;
- EKS control plane and managed node group;
- dedicated cluster and node roles.

Review costs before applying: **two NAT gateways incur hourly and data-processing charges**. For development, you can reduce to one NAT gateway, but this creates an AZ resilience trade-off.

The sample cluster enables both private and public API endpoints. Restrict the public endpoint CIDRs before production. The sample node role includes the standard worker-node, CNI, and ECR read-only policies. For stronger separation, move VPC CNI permissions to IRSA/EKS Pod Identity and remove `AmazonEKS_CNI_Policy` from the node role after configuring that identity path.

The `aws_eks_access_entry` sample is deliberately omitted from granting admin access to the node role; node role identity is not an administrator identity. Add a separate, dedicated human/operator or CI access entry and associate the minimum EKS access policy needed for Kubernetes operations.

## 6. Initialize and run Terraform locally (optional)

The same role is intended for GitHub Actions. For local testing, use an approved SSO identity with equivalent access or assume the deployment role through an approved process.

```bash
cd terraform
terraform fmt -recursive
terraform init
terraform validate
terraform plan
```

For first deployment, inspect the plan carefully. Apply only after review:

```bash
terraform apply
```

## 7. GitHub Actions

The workflow at `.github/workflows/terraform.yml` uses `id-token: write` and assumes `terraform-eks-github`. No AWS access key secret is required.

Update the role ARN and region. For production, use a GitHub Environment such as `production`, configure required reviewers and deployment branch restrictions, then update the trust policy `sub` to the environment subject. Separate `plan` and `apply` jobs; store the reviewed plan as an artifact and gate apply with environment approval. Pin every third-party action to a verified full commit SHA before production.

## 8. Verification

### Verify the role and trust policy

```bash
aws iam get-role --role-name terraform-eks-github
aws iam get-role-policy \
  --role-name terraform-eks-github \
  --policy-name TerraformEKSScopedPermissions
```

### Verify GitHub OIDC identity

The workflow runs:

```bash
aws sts get-caller-identity
```

Expected ARN shape:

```text
arn:aws:sts::111122223333:assumed-role/terraform-eks-github/<GitHub-session>
```

If `AssumeRoleWithWebIdentity` is denied, check exact `sub`, audience, repository, branch/environment, provider ARN, and `id-token: write`.

### Verify infrastructure

```bash
aws eks describe-cluster --name platform-prod-eks --region us-west-2
aws eks list-nodegroups --cluster-name platform-prod-eks --region us-west-2
aws ec2 describe-vpcs --filters Name=tag:Project,Values=platform
```

Configure kubectl only from a machine that has the required EKS access entry:

```bash
aws eks update-kubeconfig --name platform-prod-eks --region us-west-2
kubectl get nodes
```

## 9. Least-privilege tightening loop

1. Run `terraform plan` and deploy in a non-production account.
2. Review CloudTrail events generated by the assumed role.
3. For each `AccessDenied`, identify the exact API action, resource ARN, and condition keys.
4. Add only that action to the narrowest relevant statement.
5. Where supported, scope resources by ARN, region, request tags, and resource tags.
6. Re-run plan/apply and test destroy in a disposable environment.
7. Revisit policy after Terraform/provider/module upgrades.

Do not solve permission errors by attaching `AdministratorAccess`, `PowerUserAccess`, `AmazonEKSClusterPolicy` to the Terraform role, or blanket `ec2:*` / `iam:*`.

## 10. Known limitations / extensions

- This starter policy covers the VPC/EKS resources in the included Terraform code, not every AWS service.
- EC2 `Describe*` operations commonly require `"Resource": "*"`. Some EC2 create APIs also require broad resource scope because authorization spans multiple resource types. Check the Service Authorization Reference for each API.
- If Terraform manages Route 53, ACM, ALB/NLB, CloudWatch, KMS, ECR, RDS, Secrets Manager, SSM, or S3 application buckets, add service-specific statements scoped to those resources.
- If using a customer-managed KMS key for S3 state, grant the required KMS permissions on that key and ensure the key policy permits the role.
- If you enable EKS security groups for Pods, attach `AmazonEKSVPCResourceController` to the **cluster role**, not the Terraform role.
- EKS cluster role and node role are different service roles. The cluster role is assumed by EKS; node role is assumed by EC2.
- The example uses fixed account/region/role names to make resource scoping concrete. It is not safe to copy without replacing placeholders and validating all policy resources.

## References

- [GitHub OIDC in AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)
- [AWS IAM OIDC role guidance](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_create_for-idp_oidc.html)
- [EKS cluster IAM role](https://docs.aws.amazon.com/eks/latest/userguide/cluster-iam-role.html)
- [EKS node IAM role](https://docs.aws.amazon.com/eks/latest/userguide/create-node-role.html)
- [EKS service-linked role](https://docs.aws.amazon.com/eks/latest/userguide/using-service-linked-roles-eks.html)
- [Terraform S3 backend permissions and lockfile](https://developer.hashicorp.com/terraform/language/backend/s3)
- [EC2 IAM resource-level permissions](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/iam-policies-for-amazon-ec2.html)
'''
(root / "README.md").write_text(readme)

# Add concise bootstrap helper script with clear substitution notes
(root / "bootstrap.sh").write_text('''#!/usr/bin/env bash
set -euo pipefail
: "${AWS_PROFILE:=platform-admin}"
: "${AWS_REGION:=us-west-2}"
export AWS_PROFILE AWS_REGION
echo "Bootstrap identity:"
aws sts get-caller-identity
echo "Create the GitHub OIDC provider only if it is not already present."
if ! aws iam list-open-id-connect-providers --query "OpenIDConnectProviderList[?ends_with(Arn, ':oidc-provider/token.actions.githubusercontent.com')].Arn | [0]" --output text | grep -q '^arn:'; then
  aws iam create-open-id-connect-provider \\
    --url https://token.actions.githubusercontent.com \\
    --client-id-list sts.amazonaws.com
fi
aws iam create-role \\
  --role-name terraform-eks-github \\
  --description "Terraform EKS deployment from approved GitHub repository" \\
  --assume-role-policy-document file://iam/github-oidc-trust-policy.json \\
  --max-session-duration 3600
aws iam put-role-policy \\
  --role-name terraform-eks-github \\
  --policy-name TerraformEKSScopedPermissions \\
  --policy-document file://iam/terraform-execution-permissions.json
aws iam get-role --role-name terraform-eks-github
''')
(root / "bootstrap.sh").chmod(0o755)

zip_path = Path("/mnt/data/terraform-github-eks-iam.zip")
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
    for p in root.rglob("*"):
        if p.is_file():
            z.write(p, p.relative_to(root.parent))
print(f"Created {zip_path} ({zip_path.stat().st_size} bytes)")
print(f"Created {root / 'README.md'} ({(root / 'README.md').stat().st_size} bytes)")
