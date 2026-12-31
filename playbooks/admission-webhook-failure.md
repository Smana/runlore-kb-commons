---
type: Playbook
title: API requests fail with "failed calling webhook" because an admission webhook times out or is unreachable
description: Creates and updates fail with Internal error occurred failed calling webhook (context deadline exceeded, no endpoints available for service, connection refused, x509 certificate errors) or admission webhook denied the request, because a validating or mutating webhook with failurePolicy Fail is down, slow or misconfigured; rollouts, GitOps applies and pod creation stall cluster-wide or per namespace.
tags: [admission, webhook, validatingwebhookconfiguration, mutatingwebhookconfiguration, failurePolicy, timeoutSeconds, failed-calling-webhook, context-deadline-exceeded, no-endpoints-available, x509, caBundle, denied-the-request, namespaceSelector, policy-engine, kyverno, gatekeeper, cert-manager, FailedCreate, apiserver_admission_webhook_rejection_count, KubeDeploymentRolloutStuck]
timestamp: "2026-12-31"
status: active
last_validated: "2026-12-31"
---

# Symptom

API writes fail with a message naming a webhook:

```
Internal error occurred: failed calling webhook "<webhook-name>": failed to call webhook:
Post "https://<svc>.<ns>.svc:443/<path>?timeout=10s": context deadline exceeded
... no endpoints available for service "<svc>"
... tls: failed to verify certificate: x509: certificate signed by unknown authority
admission webhook "<webhook-name>" denied the request: <policy message>
```

The first three are **the webhook failing**: with `failurePolicy: Fail` (the default) the
request is refused. The last is **the webhook working**: an explicit denial, whatever the
failure policy. It surfaces as ReplicaSet `FailedCreate` events, stuck rollouts, Flux
`ReconciliationFailed` or Argo sync errors, and Helm upgrade failures, often across many
namespaces at once.

# Investigate

1. **Read the error and name the webhook.** `kube_events` on the object that failed (the
   ReplicaSet's `FailedCreate`, the Kustomization, the HelmRelease). The quoted webhook name and
   the service in the URL identify it.
2. **Read the configuration.** `list_resources` and `resource_spec` for
   `ValidatingWebhookConfiguration` and `MutatingWebhookConfiguration`: `failurePolicy`,
   `timeoutSeconds` (default 10, maximum 30), `namespaceSelector`, `objectSelector`, the
   `clientConfig.service`, and the rules (which resources and operations it intercepts).
3. **Is the backend up?** `pod_status` for the webhook's pods and `list_resources` for its
   Service's EndpointSlices. `no endpoints available` means zero ready pods.
4. **Is it slow?** `query_metrics` on
   `apiserver_admission_webhook_admission_duration_seconds` by `name`, and
   `apiserver_admission_webhook_rejection_count` by `name` and `error_type`
   (`calling_webhook_error` is a failure to call, `no_error` an explicit rejection).
5. **Is it a certificate problem?** An `x509` error means the `caBundle` in the configuration
   does not match the serving certificate: a rotated certificate whose CA injection did not
   follow (cert-manager's cainjector, or the operator's own).
6. **Is it a deadlock?** A webhook that intercepts pods in its own namespace, or that the CNI,
   DNS or storage depends on, cannot start its own replacement pods once it is down.
7. **Name the change.** `what_changed` on the webhook's owner: a chart upgrade, a new rule, a
   wider `namespaceSelector`.

# Common causes

- **The webhook's pods are down or not ready** (crash loop, evicted, scaled to zero, node loss)
  under `failurePolicy: Fail`.
- **Latency above `timeoutSeconds`**: an overloaded policy engine, or a webhook that calls an
  external service.
- **A NetworkPolicy or security group** blocking the control plane from reaching the webhook
  port.
- **A stale `caBundle`** after a certificate rotation.
- **A self-inflicted deadlock**: the webhook intercepts its own namespace or `kube-system`.
- **An uninstalled operator** that left its webhook configuration behind.
- **A legitimate denial** after a new policy landed, which is the webhook doing its job.

# Resolution

- **Restore the backend**: scale it up, fix its crash, spread its replicas and give it a
  PodDisruptionBudget. Everything blocked recovers on the next retry.
- **For a stale `caBundle`**, re-run CA injection or restart the injector; do not disable TLS
  verification.
- **For a deadlock or an orphaned configuration**, narrowing the webhook (exclude its own
  namespace and `kube-system` with a `namespaceSelector`) or removing an orphaned configuration
  is legitimate. Removing a live policy webhook to get a deploy through removes a security
  control; record it and restore it in the same incident.
- **For a denial**, fix the object to satisfy the policy, or change the policy in Git.
- **Lower blast radius for next time**: narrow `rules` and selectors, keep `timeoutSeconds`
  short, and use `failurePolicy: Ignore` only for webhooks whose absence is safe.

# Not covered

- **Writing policies** (Kyverno, Gatekeeper, ValidatingAdmissionPolicy) and judging whether a
  denial is correct.
- **Built-in admission plugins** (Pod Security Admission, ResourceQuota, LimitRanger), which
  reject without a webhook name; see the rollout-stuck playbook.
- **Conversion webhooks** for CRD versions, which fail reads as well as writes.
- **Aggregated API servers** (`KubeAggregatedAPIErrors`, metrics-server unavailable).
- Control-plane networking specifics of a managed Kubernetes service.
