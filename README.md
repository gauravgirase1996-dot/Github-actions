# Continuous Security Posture Assessment

## Overview

Implemented an automated DevSecOps security auditing workflow using
GitHub Actions to continuously identify infrastructure
misconfigurations, container vulnerabilities, Kubernetes and Helm
security risks, and accidentally exposed secrets across the software
delivery lifecycle.

The workflow runs on a daily schedule (02:00 UTC) and can also be
triggered manually, providing recurring security checks without
requiring developers to run each scanner individually.

## Objectives

-   Identify security weaknesses in Infrastructure as Code (IaC) before
    infrastructure is provisioned.
-   Detect known vulnerabilities in Docker container images before
    deployment.
-   Find insecure configurations in Kubernetes manifests and Helm
    charts.
-   Detect credentials and other sensitive information committed to the
    Git repository.
-   Make security findings visible to developers through GitHub's
    supported SARIF reporting integration.

## Security Checks and Tools

  -----------------------------------------------------------------------
  Security area           Tool                    What it checks
  ----------------------- ----------------------- -----------------------
  Terraform / IaC         tfsec                   Common security
                                                  misconfigurations in
                                                  Terraform code

  Terraform / IaC         Checkov                 Cloud infrastructure
                                                  policy violations and
                                                  insecure Terraform
                                                  configurations

  Container images        Trivy                   Known vulnerabilities
                                                  in the locally built
                                                  Docker image, focused
                                                  on Critical and High
                                                  severity

  Kubernetes manifests    Checkov                 Security
                                                  misconfigurations in
                                                  Kubernetes resource
                                                  definitions

  Helm charts             Checkov                 Security issues in
                                                  rendered or analyzed
                                                  Helm chart
                                                  configurations

  Git secrets             Gitleaks                Potentially exposed
                                                  passwords, API keys,
                                                  tokens, and other
                                                  secrets in repository
                                                  content and history
  -----------------------------------------------------------------------

## How the Workflow Works

1.  **Trigger:** GitHub Actions starts the audit every day at 02:00 UTC
    or when an authorized user manually runs the workflow.
2.  **Checkout:** Each job checks out the repository. The Gitleaks job
    fetches full Git history to support history scanning.
3.  **Terraform audit:** tfsec and Checkov inspect the `terraform/`
    directory for infrastructure security issues.
4.  **Container audit:** The workflow builds the `app` Docker image
    locally and scans it with Trivy for Critical and High severity
    vulnerabilities.
5.  **Kubernetes audit:** Checkov scans Kubernetes manifests in the
    `kubernetes/` directory.
6.  **Helm audit:** Checkov scans Helm chart definitions in the
    `helm-charts/` directory.
7.  **Secret detection:** Gitleaks checks repository content and history
    for potential secrets.
8.  **Reporting:** Checkov Terraform and Trivy findings are written in
    SARIF format and uploaded to GitHub Code Security when the
    repository and account support code-scanning uploads.

## Problems Addressed

### 1. Insecure cloud infrastructure configurations

Misconfigured infrastructure can expose cloud resources, weaken network
boundaries, or leave data insufficiently protected. Terraform scanning
helps identify common security weaknesses before infrastructure changes
are applied.

### 2. Vulnerable container images

Container images can contain outdated operating-system packages or
application dependencies with known CVEs. Trivy helps surface these
vulnerabilities before the image is promoted to an environment.

### 3. Kubernetes misconfigurations

Insecure workload settings, excessive privileges, and missing security
controls can increase the attack surface of a Kubernetes cluster.
Checkov helps identify configuration risks in Kubernetes manifests.

### 4. Insecure Helm deployment configurations

Helm charts can introduce risky Kubernetes settings through reusable
deployment templates. Scanning chart configurations helps catch
potential issues before release.

### 5. Accidental exposure of secrets

Credentials committed to source control can be copied, indexed, or
retained in Git history. Gitleaks helps detect potential secrets so they
can be investigated and remediated. If a real credential is exposed, it
must be revoked or rotated; deleting the text from a later commit is not
sufficient.

## Benefits

-   **Shift-left security:** Finds potential issues earlier in the
    development and delivery lifecycle.
-   **Continuous assessment:** Runs recurring checks without relying
    solely on manual reviews.
-   **Reduced exposure:** Helps teams identify risky infrastructure
    settings, vulnerable images, and exposed credentials.
-   **Consistent security checks:** Applies repeatable scanning across
    infrastructure, containers, Kubernetes, and Helm.
-   **Improved visibility:** Makes supported SARIF findings available in
    GitHub's security reporting experience.
-   **Compliance support:** Provides evidence of recurring security
    checks that can support internal security and governance processes.
-   **Faster remediation:** Gives engineering teams actionable findings
    to investigate and fix before release.

## Workflow Structure

``` text
GitHub Actions
    |
    +-- Terraform Security Scan
    |      +-- tfsec
    |      +-- Checkov
    |      +-- Upload Checkov SARIF
    |
    +-- Container Image Scan
    |      +-- Build Docker image
    |      +-- Trivy (CRITICAL, HIGH)
    |      +-- Upload Trivy SARIF
    |
    +-- Kubernetes Manifest Scan
    |      +-- Checkov (Kubernetes)
    |
    +-- Helm Chart Scan
    |      +-- Checkov (Helm)
    |
    +-- Secret Detection
           +-- Gitleaks
```

## Important Implementation Notes

The workflow provides useful security coverage, but several details
should be reviewed before treating it as an enforced production security
gate:

-   **Trivy failure behavior:** The current Trivy step does not
    explicitly set `exit-code: '1'`. Configure this if Critical or High
    findings must fail the job.
-   **Checkov failure policy:** Confirm the Checkov action's exit
    behavior and configure an explicit policy for when findings should
    fail the workflow.
-   **tfsec lifecycle:** tfsec capabilities have been incorporated into
    Trivy. Consider consolidating Terraform/IaC scanning on a maintained
    Trivy configuration and reviewing the tfsec action's maintenance
    status.
-   **SARIF coverage:** The workflow uploads SARIF for Checkov Terraform
    and Trivy only. Kubernetes and Helm findings currently appear
    through their action output unless SARIF reporting is separately
    configured.
-   **Secret scanning coverage:** The Gitleaks job fetches full Git
    history, which supports historical scanning. Add pull-request or
    push-triggered checks if findings should be caught closer to the
    time code is introduced.
-   **Credential response:** A detected credential should be treated as
    compromised: revoke or rotate it, investigate possible use, and
    remove it from repository history where appropriate.
-   **Permissions:** Keep GitHub token permissions limited to what each
    job requires. `security-events: write` is needed for SARIF uploads;
    avoid granting broader permissions unnecessarily.
-   **Action pinning:** For stronger supply-chain controls, pin
    third-party actions to reviewed full commit SHAs and update them
    through a controlled process.
-   **Coverage:** This workflow does not currently scan application
    dependencies independently, verify image signatures, or perform
    runtime threat detection. Add those controls if they are required by
    the security policy.

## Expected Outcome

A repeatable, scheduled security assessment that improves visibility
into infrastructure, container, Kubernetes, Helm, and source-control
risks. It helps engineering teams identify and remediate security issues
earlier, reducing the likelihood that known misconfigurations,
vulnerable images, or exposed secrets progress unnoticed into
production.

> **Note:** This workflow is a security assessment mechanism, not a
> guarantee that an application or infrastructure is secure. Production
> readiness depends on scanner configuration, failure policies,
> remediation practices, coverage, and ongoing maintenance.
