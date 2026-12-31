---
type: Playbook
title: EKS pod gets AccessDenied or no AWS credentials (IRSA or EKS Pod Identity misconfigured)
description: An EKS workload's AWS calls fail with AccessDenied (Not authorized to perform sts:AssumeRoleWithWebIdentity), InvalidIdentityToken (No OpenIDConnect provider found), "is not authorized to perform" naming the node role instead of the pod role, or no credentials at all, because its IRSA service account annotation, role trust policy, OIDC provider, Pod Identity association or agent is wrong, or the pod predates the change.
tags: [aws, eks, iam, irsa, pod-identity, eks-pod-identity-agent, serviceaccount, eks.amazonaws.com/role-arn, AssumeRoleWithWebIdentity, AssumeRoleForPodIdentity, AccessDenied, InvalidIdentityToken, trust-policy, oidc, sts, credentials, imds, node-role, AWS_ROLE_ARN, AWS_WEB_IDENTITY_TOKEN_FILE, AWS_CONTAINER_CREDENTIALS_FULL_URI]
timestamp: "2026-12-31"
status: active
last_validated: "2026-12-31"
---

# Symptom

The workload logs an AWS SDK error and fails its cloud calls. The message names the mechanism:

- `AccessDenied: Not authorized to perform sts:AssumeRoleWithWebIdentity`: IRSA's role trust
  policy does not accept this service account's token.
- `InvalidIdentityToken: No OpenIDConnect provider found in your account for <issuer>`: the
  cluster's OIDC provider is not registered in IAM.
- `User: arn:aws:sts::<account>:assumed-role/<role>/<session> is not authorized to perform:
  <action> on resource: <arn>`: credentials work, but the **role named** lacks the permission.
  If that role is the node's instance role, the pod never got its own credentials and fell
  through to the instance metadata service.
- No credentials at all, or connection errors to `169.254.170.23`: Pod Identity's agent is
  unreachable or the pod has no association.

# Investigate

1. **Which mechanism, and is it wired into the pod?** `resource_spec` on the pod: IRSA injects
   `AWS_ROLE_ARN` and `AWS_WEB_IDENTITY_TOKEN_FILE`
   (`/var/run/secrets/eks.amazonaws.com/serviceaccount/token`); Pod Identity injects
   `AWS_CONTAINER_CREDENTIALS_FULL_URI` (`http://169.254.170.23/v1/credentials`) and
   `AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE`. Neither present means the pod was created before
   the annotation or association existed, or the mutating webhook did not run: both are applied
   only at pod creation.
2. **Read the service account.** `resource_spec` on the ServiceAccount: the
   `eks.amazonaws.com/role-arn` annotation for IRSA. A typo in the ARN or the wrong account is
   common.
3. **Which role does the error name?** The node role means the fallback to instance metadata;
   the expected role with a permission error means the policy, not the wiring.
4. **See the denied call.** `cloud_what_changed` with `failed_only=true` on the role (as CloudTrail
   records it) lists rejected `AssumeRoleWithWebIdentity` or `AssumeRoleForPodIdentity` calls
   and their error codes; without `failed_only`, recent changes to the role's trust or permission
   policies (`UpdateAssumeRolePolicy`, `DetachRolePolicy`, `PutRolePolicy`) and to Pod Identity
   associations. Allow about 15 minutes of audit-log lag.
5. **IRSA trust policy.** By hand, `aws iam get-role --role-name <role>`: the principal must be
   the cluster's OIDC provider, the action `sts:AssumeRoleWithWebIdentity`, and the conditions
   `<issuer>:sub = system:serviceaccount:<namespace>:<serviceaccount>` and
   `<issuer>:aud = sts.amazonaws.com`. A renamed namespace or service account breaks `sub`.
6. **Pod Identity.** By hand, `aws eks list-pod-identity-associations --cluster-name <c>` for the
   namespace and service account. The role's trust must allow principal `pods.eks.amazonaws.com`
   with `sts:AssumeRole` and `sts:TagSession`. `pod_status` on the `eks-pod-identity-agent`
   DaemonSet on the pod's node; the agent listens on `169.254.170.23` and `[fd00:ec2::23]` and
   fails to start on nodes with IPv6 disabled unless configured otherwise. Nodes need
   `eks-auth:AssumeRoleForPodIdentity`, and private subnets without internet need the EKS Auth
   VPC endpoint.
7. **Name the change.** `what_changed` on the workload and service account, plus the cloud
   changes from step 4.

# Common causes

- **The pod predates the annotation or association**: it runs with no injected credentials.
- **A namespace or service account renamed**, so the trust policy's `sub` no longer matches.
- **The OIDC provider missing** after a cluster rebuild, or the role in another account.
- **Both IRSA and Pod Identity configured**: the SDK credential chain takes web identity (IRSA)
  first, so a correct Pod Identity association is ignored while the IRSA role keeps winning.
- **Static `AWS_ACCESS_KEY_ID` in the environment**, which wins over both.
- **The Pod Identity agent not running** on the node, or the EKS Auth API unreachable.
- **An SDK too old** for the mechanism, or a client that caches credentials past expiry.
- **A permission removed from the role**, the plain policy case.

# Resolution

- **Restart the workload** after fixing the annotation or association, so new pods get the
  credentials injected.
- **Fix the trust policy** to the exact `sub` and `aud`, or the Pod Identity association to the
  right namespace and service account, in the code that owns IAM.
- **Pick one mechanism per service account** and remove the other.
- **Restore the agent** (add-on health, IPv6 setting) or the EKS Auth endpoint.
- **Block the fallback to the node role** (IMDSv2 with a hop limit of 1) so a broken setup fails
  loudly instead of borrowing the node's permissions.

# Not covered

- **IAM policy authoring** and least-privilege design.
- **Cross-account role chaining** beyond reading the error.
- **Credentials for controllers outside EKS** or on self-managed clusters.
- **Secrets fetched with these credentials**: the ExternalSecret playbook.
- Crossplane and other provider configs: the Crossplane playbook.
