from pathlib import Path
import json, zipfile, shutil

root = Path("/mnt/data/terraform-github-eks-iam")
# Correct IAM permissions: remove unconditioned PassRole and instance-profile permissions
p = root / "iam" / "terraform-execution-permissions.json"
pol = json.loads(p.read_text())
for stmt in pol["Statement"]:
    if stmt["Sid"] == "CreateAndManageOnlyNamedTerraformRoles":
        stmt["Action"] = [a for a in stmt["Action"] if a not in [
            "iam:PassRole", "iam:CreateInstanceProfile", "iam:DeleteInstanceProfile",
            "iam:AddRoleToInstanceProfile", "iam:RemoveRoleFromInstanceProfile"
        ]]
p.write_text(json.dumps(pol, indent=2))

# Rewrite valid HCL variable declarations and eliminate a mistaken node-role access entry.
(root / "terraform" / "variables.tf").write_text('''variable "aws_region" {
  type    = string
  default = "us-west-2"
}

variable "project" {
  type    = string
  default = "platform"
}

variable "environment" {
  type    = string
  default = "prod"
}

variable "cluster_name" {
  type    = string
  default = "platform-prod-eks"
}

variable "kubernetes_version" {
  type    = string
  default = "1.33"
}

variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16"
}

variable "public_subnet_cidrs" {
  type    = list(string)
  default = ["10.20.0.0/24", "10.20.1.0/24"]
}

variable "private_subnet_cidrs" {
  type    = list(string)
  default = ["10.20.10.0/24", "10.20.11.0/24"]
}

variable "node_instance_types" {
  type    = list(string)
  default = ["t3.medium"]
}

variable "node_desired_size" {
  type    = number
  default = 2
}

variable "node_min_size" {
  type    = number
  default = 1
}

variable "node_max_size" {
  type    = number
  default = 4
}
''')
mainp = root / "terraform" / "main.tf"
s = mainp.read_text()
s = s.replace('''  route { cidr_block = "0.0.0.0/0"; gateway_id = aws_internet_gateway.main.id }''','''  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }''')
s = s.replace('''  egress { from_port = 0; to_port = 0; protocol = "-1"; cidr_blocks = ["0.0.0.0/0"] }''','''  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }''')
start = s.find('resource "aws_eks_access_entry" "terraform_admin"')
if start != -1:
    end = s.find('\\n\\nresource "aws_eks_node_group"', start)
    s = s[:start] + s[end+2:]
mainp.write_text(s)

# Correct README notes about access entries and make trust-policy caveat prominent.
rp = root / "README.md"
r = rp.read_text()
r = r.replace('''The sample node role includes the standard worker-node, CNI, and ECR read-only policies. For stronger separation, move VPC CNI permissions to IRSA/EKS Pod Identity and remove `AmazonEKS_CNI_Policy` from the node role after configuring that identity path.

The `aws_eks_access_entry` sample is deliberately omitted from granting admin access to the node role; node role identity is not an administrator identity. Add a separate, dedicated human/operator or CI access entry and associate the minimum EKS access policy needed for Kubernetes operations.''','''The sample node role includes the standard worker-node, CNI, and ECR read-only policies. For stronger separation, move VPC CNI permissions to IRSA/EKS Pod Identity and remove `AmazonEKS_CNI_Policy` from the node role after configuring that identity path.

The Terraform sample does not grant Kubernetes administrator access. Add a separate, dedicated human/operator or CI access entry and associate the minimum EKS access policy needed for Kubernetes operations. Do not use the worker-node role as an administrator identity.''')
rp.write_text(r)

zip_path = Path("/mnt/data/terraform-github-eks-iam.zip")
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
    for f in root.rglob("*"):
        if f.is_file():
            z.write(f, f.relative_to(root.parent))
print("Updated implementation archive:", zip_path, zip_path.stat().st_size)
