# AWS Terraform Execution IAM Role — Best-Practice Guide

A practical guide to creating a dedicated AWS IAM role for Terraform, using temporary credentials and GitHub Actions OIDC. The examples use Amazon EKS as the target infrastructure.

> **Important:** This is a reference implementation and learning guide, not a universal drop-in permissions policy. The exact permissions depend on the Terraform resources and provider operations in your repository. Test in a non-production account, inspect denied actions, and tighten permissions before production use.

## Table of contents

1. [Purpose and architecture](#1-purpose-and-architecture)
2. [Understand the three IAM roles](#2-understand-the-three-iam-roles)
3. [Trust policy vs permissions policy](#3-trust-policy-vs-permissions-policy)
4. [Choose how Terraform authenticates](#4-choose-how-terraform-authenticates)
5. [Prerequisites and placeholders](#5-prerequisites-and-placeholders)
6. [Create the GitHub OIDC provider](#6-create-the-github-oidc-provider)
7. [Create the Terraform execution role trust policy](#7-create-the-terraform-execution-role-trust-policy)
8. [Create the IAM role](#8-create-the-iam-role)
9. [Attach Terraform permissions](#9-attach-terraform-permissions)
10. [Configure Terraform state storage](#10-configure-terraform-state-storage)
11. [Configure GitHub Actions](#11-configure-github-actions)
12. [Verify the role](#12-verify-the-role)
13. [How the EKS cluster role is created and passed](#13-how-the-eks-cluster-role-is-created-and-passed)
14. [Least-privilege and production practices](#14-least-privilege-and-production-practices)
15. [Troubleshooting](#15-troubleshooting)
16. [Implementation checklist](#16-implementation-checklist)
17. [Official references](#17-official-references)

---

## 1. Purpose and architecture

The **Terraform execution role** is the AWS identity Terraform assumes when it creates, reads, updates, or deletes infrastructure.

For an EKS project, Terraform may manage:

- VPCs, subnets, route tables, internet/NAT gateways
- Security groups and network interfaces
- EKS clusters and managed node groups
- IAM roles and policy attachments
- EC2 launch templates and Auto Scaling resources
- Load balancers and related resources
- An S3 remote state backend

Recommended authentication for GitHub Actions:

```text
GitHub Actions workflow
        |
        | requests an OIDC identity token
        v
GitHub OIDC provider
        |
        | AWS STS validates token and role trust policy
        v
terraform-eks-deployer IAM role
        |
        | temporary AWS credentials
        v
Terraform AWS provider
        |
        +--> VPC / networking
        +--> IAM roles and policies
        +--> EKS cluster / node groups
        +--> Other AWS resources
```

### Why use this pattern?

| Practice | Reason |
|---|---|
| Dedicated execution role | Keeps infrastructure automation separate from human/admin access. |
| Temporary credentials | Avoids long-lived AWS access keys in CI/CD. |
| OIDC federation | GitHub Actions can authenticate to AWS without storing AWS access keys as GitHub secrets. |
| Least privilege | Limits what a compromised workflow or runner can do. |
| Restricted trust policy | Limits which repository, branch, or deployment environment can assume the role. |
| Separate environment roles | Helps prevent development automation from modifying production. |
| Remote state and locking | Keeps state centralized and helps prevent concurrent state writes. |

---

## 2. Understand the three IAM roles

Do not confuse these roles. They have different responsibilities.

| Role | Who assumes/uses it? | Responsibility |
|---|---|---|
| `terraform-eks-deployer` | Terraform running in GitHub Actions (or another approved runner) | Creates and manages AWS infrastructure. |
| `eks-cluster-role` | Amazon EKS service | Allows the EKS service to perform AWS operations required for cluster management. |
| `AWSServiceRoleForAmazonEKS` | AWS EKS service, through the service-linked-role mechanism | Special AWS-managed service-linked role used by EKS. |

A fourth role is commonly used:

| Role | Who uses it? | Responsibility |
|---|---|---|
| EKS node IAM role | EC2 worker nodes | Allows nodes to interact with AWS services, such as retrieving container images from ECR, subject to attached policies. |

### Typical flow

1. A bootstrap administrator creates the GitHub OIDC provider and Terraform execution role.
2. GitHub Actions obtains an OIDC token.
3. AWS STS checks the role's trust policy and issues temporary credentials.
4. Terraform assumes `terraform-eks-deployer`.
5. Terraform creates `eks-cluster-role` and attaches the required policy.
6. Terraform passes `eks-cluster-role` to EKS using `iam:PassRole`.
7. EKS assumes that cluster role.
8. EKS uses its service-linked role where required.

The Terraform execution role is the **caller** that provisions infrastructure. The EKS cluster role is the **service role** that EKS uses.

---

## 3. Trust policy vs permissions policy

An IAM role has two distinct policy concepts.

| Policy | Question it answers |
|---|---|
| Trust policy (assume-role policy) | **Who is allowed to assume this role?** |
| Permissions policy | **What can the role do after it has been assumed?** |

For `terraform-eks-deployer`:

- The trust policy allows a specific GitHub Actions identity to assume the role.
- The permissions policy allows Terraform to perform specific AWS API operations.

The trust policy does not grant permission to create an EKS cluster. The permissions policy does not, by itself, allow GitHub to assume the role.

---

## 4. Choose how Terraform authenticates

### Option A: Local development — AWS IAM Identity Center

For a developer running Terraform locally, use AWS IAM Identity Center (SSO) where available.

```bash
aws configure sso
aws sso login --profile dev
aws sts get-caller-identity --profile dev
```

Configure Terraform to use the profile:

```bash
export AWS_PROFILE=dev
export AWS_REGION=us-west-2
```

The Identity Center permission set should grant the appropriate access. Avoid creating permanent IAM access keys for routine local development.

### Option B: GitHub Actions — OIDC

For CI/CD, use GitHub OIDC:

- GitHub issues an identity token to the workflow.
- AWS validates the token against the configured OIDC provider and IAM role trust policy.
- AWS STS returns temporary credentials.
- The workflow uses those credentials to run Terraform.

Do not store long-lived `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` values in GitHub secrets when OIDC is available.

This guide implements Option B.

---

## 5. Prerequisites and placeholders

You need:

- An AWS account.
- An administrative/bootstrap identity allowed to configure IAM.
- A GitHub repository containing Terraform configuration.
- A GitHub Actions workflow.
- AWS CLI installed and configured for the bootstrap identity.
- Terraform and the AWS provider in the repository.

Example values used below — replace them with your own:

| Setting | Example |
|---|---|
| AWS account ID | `111122223333` |
| AWS region | `us-west-2` |
| GitHub owner/org | `YOUR_ORG` |
| GitHub repository | `YOUR_REPOSITORY` |
| Deployment branch | `main` |
| Terraform execution role | `terraform-eks-deployer` |
| EKS cluster role | `eks-cluster-role` |
| EKS cluster name | `dev-cluster` |

Confirm the bootstrap identity and account:

```bash
aws sts get-caller-identity
aws configure get region
```

Use an identity authorized to create IAM identity providers and roles. The execution role cannot create itself before it exists; this initial setup is the **bootstrap step**.

---

## 6. Create the GitHub OIDC provider

An OIDC identity provider registers GitHub as a federated identity source in the AWS account.

In the AWS console:

1. Open **IAM**.
2. Select **Identity providers**.
3. Choose **Add provider**.
4. Select **OpenID Connect**.
5. Set the provider URL to:

   ```text
   https://token.actions.githubusercontent.com
   ```

6. Set the audience to:

   ```text
   sts.amazonaws.com
   ```

7. Create the provider.

The provider ARN will look like:

```text
arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com
```

Create this provider once per AWS account for GitHub Actions, then reference it in the trust policies of roles that need GitHub federation.

**Why?** AWS needs a configured identity provider before it can validate GitHub's OIDC tokens for role assumption.

---

## 7. Create the Terraform execution role trust policy

Create a file named `terraform-role-trust-policy.json`:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Federated": "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com"
      },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": "repo:YOUR_ORG/YOUR_REPOSITORY:ref:refs/heads/main"
        }
      }
    }
  ]
}
```

Replace:

- `111122223333` with your AWS account ID.
- `YOUR_ORG` with your GitHub username or organization.
- `YOUR_REPOSITORY` with the repository name.

### What each field means

| Field | Meaning |
|---|---|
| `Principal.Federated` | The GitHub OIDC provider AWS trusts. |
| `Action` | Allows the OIDC token to be exchanged for an AWS role session. |
| `aud` | Restricts the token audience to AWS STS. |
| `sub` | Restricts which GitHub repository/ref or environment can assume the role. |

### Why restrict the subject (`sub`)?

If the trust policy allows every repository or branch, an unintended workflow might obtain AWS credentials. Restricting the subject reduces that risk.

The example allows only the specified repository's `main` branch. It is intentionally restrictive.

If your workflow uses a GitHub **Environment** instead of a branch-based subject, the subject claim may be environment-based, for example:

```text
repo:YOUR_ORG/YOUR_REPOSITORY:environment:production
```

In that case, configure the trust policy for the environment subject and protect the GitHub Environment with required reviewers and deployment branch rules.

**GitHub OIDC subject-format note:** GitHub has introduced immutable subject claim formats for certain repositories. Before deploying this policy, inspect the actual `sub` claim format documented for your repository and use the matching condition. Do not assume every repository uses the same subject format.

---

## 8. Create the IAM role

Create the role using the bootstrap identity:

```bash
aws iam create-role \
  --role-name terraform-eks-deployer \
  --assume-role-policy-document file://terraform-role-trust-policy.json \
  --description "Terraform execution role for EKS infrastructure"
```

At this point:

- The role exists.
- The trust policy controls who can assume it.
- It does not yet have the infrastructure permissions Terraform needs.

This separation is intentional: first define who can assume the role, then grant only the required actions.

---

## 9. Attach Terraform permissions

### 9.1 Start from the Terraform configuration

Do not choose permissions solely from a generic EKS checklist. Review every Terraform resource and data source in the project, including:

- Resource types and operations (create, read, update, delete).
- Data sources used to look up existing resources.
- IAM roles and policy attachments.
- VPC and networking resources.
- EKS cluster and node group resources.
- State backend and KMS encryption requirements.

Terraform normally refreshes and reads resources as part of planning and applying. A role that can create a resource but cannot read it may still fail during plan or refresh.

### 9.2 Example EKS-focused permissions policy

The following is an **illustrative starting point**, not a complete policy for a full EKS platform. It covers selected cluster and cluster-role operations. It does not grant all VPC, subnet, route-table, security-group, node-group, load-balancer, KMS, or state-backend permissions.

Create `terraform-eks-permissions.json`:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ManageEKSClusters",
      "Effect": "Allow",
      "Action": [
        "eks:CreateCluster",
        "eks:DescribeCluster",
        "eks:DeleteCluster",
        "eks:ListClusters"
      ],
      "Resource": "*"
    },
    {
      "Sid": "ManageDedicatedEKSClusterRole",
      "Effect": "Allow",
      "Action": [
        "iam:CreateRole",
        "iam:GetRole",
        "iam:TagRole",
        "iam:UpdateAssumeRolePolicy",
        "iam:AttachRolePolicy",
        "iam:DetachRolePolicy",
        "iam:ListAttachedRolePolicies",
        "iam:DeleteRole"
      ],
      "Resource": "arn:aws:iam::111122223333:role/eks-cluster-role"
    },
    {
      "Sid": "PassOnlyEKSClusterRole",
      "Effect": "Allow",
      "Action": "iam:PassRole",
      "Resource": "arn:aws:iam::111122223333:role/eks-cluster-role",
      "Condition": {
        "StringEquals": {
          "iam:PassedToService": "eks.amazonaws.com"
        }
      }
    },
    {
      "Sid": "CreateEKSServiceLinkedRoleIfRequired",
      "Effect": "Allow",
      "Action": "iam:CreateServiceLinkedRole",
      "Resource": "arn:aws:iam::111122223333:role/aws-service-role/eks.amazonaws.com/AWSServiceRoleForAmazonEKS",
      "Condition": {
        "StringEquals": {
          "iam:AWSServiceName": "eks.amazonaws.com"
        }
      }
    }
  ]
}
```

Check the current AWS service-linked-role documentation and policy authorization details for the exact resource and condition requirements in your account before using this statement. The EKS service name used for `iam:AWSServiceName` is `eks.amazonaws.com`.

### 9.3 Understand the important permissions

#### `eks:CreateCluster`

Allows the execution role to request EKS cluster creation. In a production policy, scope resource-level actions to the intended cluster ARN pattern wherever the action supports resource-level authorization. Some EKS list/read operations have different resource-level support, so separate statements as needed.

For example, a cluster-specific ARN looks like:

```text
arn:aws:eks:us-west-2:111122223333:cluster/dev-cluster
```

A wildcard such as `cluster/*` allows matching cluster names in that account and region for actions that support that resource scope.

#### `iam:CreateServiceLinkedRole`

Allows creation of the special AWS service-linked role used by EKS, if it does not already exist and AWS needs it.

The service-linked role is associated with the EKS service, not with a particular cluster name. It is generally shared by EKS in the account rather than created once per cluster.

If the service-linked role already exists, this create permission may not be needed for another cluster creation.

#### `iam:PassRole`

Allows Terraform to pass an existing IAM role to an AWS service.

For example, the EKS cluster resource references the cluster role:

```hcl
resource "aws_eks_cluster" "main" {
  name     = "dev-cluster"
  role_arn = aws_iam_role.eks_cluster_role.arn

  # vpc_config and other required configuration go here
}
```

The Terraform execution role must have `iam:PassRole` for that role. `iam:PassRole` does **not** create the role and does **not** attach policies to it. It authorizes passing the existing role to the service.

The `iam:PassedToService` condition narrows the use to EKS. Keep the resource ARN restricted to the specific cluster role or a carefully chosen role-name prefix.

### 9.4 Attach the policy as an inline role policy

For this example:

```bash
aws iam put-role-policy \
  --role-name terraform-eks-deployer \
  --policy-name TerraformEKSDeploymentPolicy \
  --policy-document file://terraform-eks-permissions.json
```

An inline policy is attached directly to this role. A customer-managed policy is often preferable when you need controlled reuse across multiple roles or centralized policy lifecycle management.

### 9.5 Additional permissions depend on what Terraform manages

| Terraform manages | Permission areas to investigate |
|---|---|
| VPC and subnets | EC2 VPC, subnet, route, gateway and address operations |
| Security groups | EC2 security-group create, describe, authorize, revoke and delete operations |
| EKS cluster | EKS create, describe, update, delete and relevant tagging operations |
| EKS managed node groups | EKS node-group operations and the node role's `iam:PassRole` |
| Cluster IAM role | IAM create, read, tag, attach/detach policy and delete operations |
| Launch templates / Auto Scaling | EC2 launch-template and Auto Scaling operations |
| Load balancers | Elastic Load Balancing operations, if managed by Terraform |
| KMS encryption | KMS key metadata and cryptographic permissions as required by the design |
| S3 backend | S3 state-object and lockfile permissions |
| KMS-encrypted S3 state | Required KMS permissions for the selected key |

Do not copy a broad list of permissions into production without checking the resource operations and AWS service authorization references. Some actions support resource-level ARNs; others require `"Resource": "*"`. Split statements to scope supported actions as tightly as possible.

### 9.6 Use policy simulation and access evidence

Useful checks include:

```bash
aws iam get-role \
  --role-name terraform-eks-deployer

aws iam list-role-policies \
  --role-name terraform-eks-deployer

aws iam get-role-policy \
  --role-name terraform-eks-deployer \
  --policy-name TerraformEKSDeploymentPolicy
```

Use IAM Access Analyzer policy validation and policy generation from CloudTrail activity where appropriate. Test the actual Terraform plan/apply workflow in a non-production environment and refine permissions from observed access needs. Remember that a successful test does not prove the policy is complete for every future resource operation.

---

## 10. Configure Terraform state storage

For shared or automated Terraform deployments, use a remote state backend rather than relying on a local `terraform.tfstate` file on a runner.

Recommended baseline:

- Dedicated S3 bucket for Terraform state.
- S3 bucket versioning enabled.
- Encryption enabled.
- Block public access enabled.
- Narrow bucket and object permissions.
- S3 lockfile enabled for state locking.
- Separate state keys for different environments and workspaces as appropriate.

Example backend:

```hcl
terraform {
  backend "s3" {
    bucket       = "company-terraform-state"
    key          = "eks/dev/terraform.tfstate"
    region       = "us-west-2"
    encrypt      = true
    use_lockfile = true
  }
}
```

The bucket must exist before `terraform init` can use it. Bootstrap it separately or manage it through a separate state/configuration.

### Example state permissions to evaluate

For an S3 backend using the lockfile mechanism, the role generally needs permissions appropriate to the specific state object and lockfile object, such as:

- `s3:ListBucket` scoped to the state bucket and restricted by prefix where possible.
- `s3:GetObject` and `s3:PutObject` for the state object.
- The required `s3:GetObject`, `s3:PutObject`, and `s3:DeleteObject` operations for the lockfile, according to the backend's locking behavior.
- KMS permissions if using a customer-managed KMS key.

Do not grant `s3:*` on all buckets. Scope access to the one state bucket and the relevant state prefix. Check the current Terraform S3 backend documentation for the exact permissions for your Terraform version and configuration.

**Why remote state and locking?** If two workflows try to modify the same state at once, locking helps prevent conflicting state updates. S3 versioning helps recover earlier state object versions after an accidental overwrite.

---

## 11. Configure GitHub Actions

The workflow must have permission to request an OIDC token.

Example `.github/workflows/terraform.yml`:

```yaml
name: Terraform EKS Deployment

on:
  workflow_dispatch:

permissions:
  contents: read
  id-token: write

jobs:
  terraform:
    runs-on: ubuntu-latest

    steps:
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Configure AWS credentials
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: arn:aws:iam::111122223333:role/terraform-eks-deployer
          aws-region: us-west-2

      - name: Verify AWS identity
        run: aws sts get-caller-identity

      - name: Setup Terraform
        uses: hashicorp/setup-terraform@v3

      - name: Terraform Init
        run: terraform init

      - name: Terraform Validate
        run: terraform validate

      - name: Terraform Plan
        run: terraform plan -out=tfplan

      # For production, use a protected deployment environment and
      # require approval before applying the reviewed plan.
      - name: Terraform Apply
        if: github.ref == 'refs/heads/main'
        run: terraform apply -auto-approve tfplan
```

### What does `id-token: write` mean?

```yaml
permissions:
  contents: read
  id-token: write
```

- `contents: read` allows the workflow to check out repository content.
- `id-token: write` allows the workflow to request a GitHub OIDC token.
- `id-token: write` does **not** grant AWS resource permissions.
- AWS decides whether the token can assume a role by evaluating the IAM role's trust policy.
- The permissions attached to the assumed AWS role determine what Terraform can do in AWS.

### Production workflow safeguards

- Pin third-party actions to verified full commit SHAs rather than relying only on mutable tags.
- Use a protected GitHub Environment for production.
- Require reviewers for production deployments.
- Restrict which branches can deploy to that environment.
- Separate plan and apply stages where appropriate.
- Review the plan before applying.
- Avoid running privileged deployment workflows for untrusted pull-request code.
- Do not expose production credentials to forked pull requests.

---

## 12. Verify the role

### 12.1 Verify the assumed identity in GitHub Actions

Run:

```bash
aws sts get-caller-identity
```

An assumed-role ARN should look similar to:

```text
arn:aws:sts::111122223333:assumed-role/terraform-eks-deployer/GitHubActions
```

This confirms the workflow is using the intended role.

### 12.2 Inspect the role from an administrative session

```bash
aws iam get-role \
  --role-name terraform-eks-deployer
```

Inspect inline policies:

```bash
aws iam list-role-policies \
  --role-name terraform-eks-deployer
```

Read the inline policy:

```bash
aws iam get-role-policy \
  --role-name terraform-eks-deployer \
  --policy-name TerraformEKSDeploymentPolicy
```

Inspect attached managed policies, if any:

```bash
aws iam list-attached-role-policies \
  --role-name terraform-eks-deployer
```

### 12.3 Test safely

1. Run `terraform init`.
2. Run `terraform validate`.
3. Run `terraform plan`.
4. Review all proposed changes.
5. Apply only in a development/test environment first.
6. Review CloudTrail events and any `AccessDenied` messages.
7. Add only the missing, justified permissions.
8. Repeat the test after narrowing or changing policies.

A policy simulator is useful, but it may not fully reproduce every service-specific authorization, resource policy, condition, or runtime behavior. Always test the real workflow safely.

---

## 13. How the EKS cluster role is created and passed

The Terraform execution role creates the EKS cluster role. The cluster role is a separate IAM role assumed by the EKS service.

Example Terraform:

```hcl
resource "aws_iam_role" "eks_cluster_role" {
  name = "eks-cluster-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "eks.amazonaws.com"
      }
      Action = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "cluster_policy" {
  role       = aws_iam_role.eks_cluster_role.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"
}

resource "aws_eks_cluster" "main" {
  name     = "dev-cluster"
  role_arn = aws_iam_role.eks_cluster_role.arn

  vpc_config {
    subnet_ids = var.private_subnet_ids
  }

  depends_on = [
    aws_iam_role_policy_attachment.cluster_policy
  ]
}
```

The `role_arn` reference creates a Terraform dependency on the role. The explicit `depends_on` ensures the policy attachment is completed before cluster creation.

### What each role does

| Role | Purpose |
|---|---|
| `terraform-eks-deployer` | Creates the role, attaches policies, passes the role, and requests cluster creation. |
| `eks-cluster-role` | Assumed by EKS to perform AWS operations required by the cluster. |
| `AWSServiceRoleForAmazonEKS` | Special service-linked role used by the EKS service. |

### What does `AmazonEKSClusterPolicy` do?

It grants the EKS cluster role AWS permissions required for EKS cluster operations. The precise permissions are defined by the current AWS-managed policy document, which AWS can update.

Inspect the current default version rather than assuming the policy's permissions never change:

```bash
aws iam get-policy \
  --policy-arn arn:aws:iam::aws:policy/AmazonEKSClusterPolicy

aws iam get-policy-version \
  --policy-arn arn:aws:iam::aws:policy/AmazonEKSClusterPolicy \
  --version-id <DEFAULT_VERSION_ID>
```

`AmazonEKSVPCResourceController` is a separate policy used for specific VPC Resource Controller capabilities, notably features such as security groups for Pods. It is not automatically required for every EKS cluster.

---

## 14. Least-privilege and production practices

| Best practice | Why it matters |
|---|---|
| Use OIDC or IAM Identity Center | Avoids long-lived access keys. |
| Dedicated Terraform role | Separates deployment access from human administration. |
| Restrict the trust policy | Only approved identities/workflows can assume the role. |
| Restrict `iam:PassRole` | Prevents Terraform from passing arbitrary roles to services. |
| Scope resource ARNs | Limits access to specific resources where AWS supports resource-level permissions. |
| Separate dev and production roles | Reduces the blast radius of a compromised dev workflow. |
| Protect production environments | Adds human approval and branch controls. |
| Remote state with locking | Reduces state conflicts and supports recovery. |
| CloudTrail monitoring | Provides an audit trail of AWS API activity. |
| IAM Access Analyzer | Helps validate policies and identify access that can be narrowed. |
| Review permissions periodically | Keeps the role aligned with actual infrastructure needs. |
| Avoid `AdministratorAccess` for routine CI | Prevents unnecessary account-wide permissions. |

### Suggested environment layout

```text
GitHub Actions
    |
    +--> terraform-dev-role
    |       +--> Development resources
    |       +--> Development state prefix
    |
    +--> terraform-prod-role
            +--> Production resources
            +--> Production state prefix
            +--> Protected environment / required approval
```

Use distinct trust conditions, permissions and state paths for each environment.

---

## 15. Troubleshooting

### `Not authorized to perform: sts:AssumeRoleWithWebIdentity`

Check:

- The GitHub OIDC provider exists in the same AWS account.
- The provider URL is correct.
- The token audience is `sts.amazonaws.com`.
- The role trust policy's `sub` matches the actual workflow identity.
- The workflow has `id-token: write`.
- The workflow is running from the permitted repository/ref or GitHub Environment.

### `Not authorized to perform: iam:PassRole`

Check:

- The role ARN in the Terraform `aws_eks_cluster` resource is the same role ARN allowed by the execution role's policy.
- The execution role has `iam:PassRole`.
- The `iam:PassedToService` condition matches the service receiving the role.
- The target role's trust policy allows the EKS service to assume it.

### `Not authorized to perform: eks:CreateCluster`

Check:

- The execution role has `eks:CreateCluster`.
- The resource ARN matches the target cluster and region, if the action is resource-scoped.
- There is no explicit deny in another applicable policy.
- The cluster role ARN and other required cluster parameters are valid.

### Terraform can create a cluster but cannot create networking

The execution role needs additional EC2 permissions for the networking resources managed by the Terraform configuration. Add only the actions and resource scopes required by those resources.

### Terraform state access is denied

Check:

- S3 bucket and object permissions.
- State key prefix.
- Lockfile permissions.
- KMS key permissions if using a customer-managed key.
- Bucket policy and any explicit denies.

---

## 16. Implementation checklist

- [ ] Confirm the AWS account and region.
- [ ] Choose the Terraform runner and authentication method.
- [ ] Create or verify the GitHub OIDC provider.
- [ ] Create a restricted role trust policy.
- [ ] Create `terraform-eks-deployer`.
- [ ] Add only the permissions required by the Terraform configuration.
- [ ] Restrict `iam:PassRole` to the intended service and target role.
- [ ] Configure the S3 remote state bucket, versioning, encryption and lockfile.
- [ ] Add `id-token: write` to the GitHub Actions workflow.
- [ ] Verify the assumed role with `aws sts get-caller-identity`.
- [ ] Run Terraform plan and apply in a non-production environment.
- [ ] Review CloudTrail and denied API calls.
- [ ] Narrow permissions and validate again.
- [ ] Configure protected production deployment and separate production access.

---

## 17. Official references

- [AWS IAM roles](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles.html)
- [AWS IAM policy and permissions](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies.html)
- [AWS IAM OIDC identity providers](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_oidc.html)
- [GitHub Actions OIDC with AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)
- [Configure AWS credentials for GitHub Actions](https://github.com/aws-actions/configure-aws-credentials)
- [Amazon EKS cluster IAM role](https://docs.aws.amazon.com/eks/latest/userguide/cluster-iam-role.html)
- [Amazon EKS service-linked role](https://docs.aws.amazon.com/eks/latest/userguide/using-service-linked-roles-eks.html)
- [Terraform S3 backend](https://developer.hashicorp.com/terraform/language/backend/s3)
- [AWS IAM Access Analyzer](https://docs.aws.amazon.com/IAM/latest/UserGuide/what-is-access-analyzer.html)

---

## Final recommendation

For a production-oriented Terraform deployment:

1. Use IAM Identity Center for approved local development.
2. Use GitHub OIDC for GitHub Actions.
3. Create a dedicated `terraform-eks-deployer` role.
4. Restrict its trust policy to the approved repository and deployment branch/environment.
5. Grant only the AWS permissions required by the Terraform code.
6. Restrict `iam:PassRole` to the intended EKS role.
7. Store Terraform state in a protected, versioned S3 bucket with locking.
8. Use a separate role and approval process for production.

**Do not start with `AdministratorAccess` and leave it permanently.** Start with a narrow design, test the actual Terraform workflow, use access evidence to identify missing permissions, and refine the policy.
