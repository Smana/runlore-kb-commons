---
type: Playbook
title: Connections time out because a NetworkPolicy silently drops them
description: Connections between pods, or from pods to external endpoints, hang and time out (i/o timeout, context deadline exceeded) instead of being refused, because a NetworkPolicy denies them, often after a namespace adopted default deny; dependants report timeouts, TargetDown fires for blocked scrapes.
tags: [network, networkpolicy, cni, cilium, calico, egress, ingress, deny, drop, default-deny, timeout, i/o-timeout, connectivity, namespaceSelector, podSelector, KubePodNotReady, TargetDown, KubeDeploymentReplicasMismatch]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

A workload cannot reach a dependency, and the tell is the **failure mode**: connections hang
and time out rather than being refused. `connection refused` means something answered and said
no; `i/o timeout` or `context deadline exceeded` against a name that resolves means packets
are dropped, by a policy, a firewall or a missing route.

No upstream alert names a policy denial. It surfaces as application timeouts and 5xx,
`TargetDown` when scrapes are blocked, or `KubePodNotReady` when readiness probes call the
dependency. Strong circumstantial evidence: **nothing in the application changed** and a whole
namespace broke at once.

# Investigate

1. **Ask the CNI for verdicts.** `network_drops` (namespace, optionally the pod) returns the
   policy denials or flow-log drops the platform records, with source, destination and port.
   A drop on the failing flow is a definite answer; none means look elsewhere (security
   groups, routes, the dependency itself).
2. **List the policies that select either end.** `list_resources` and `resource_spec` for
   `NetworkPolicy` in both namespaces. **A pod selected by any policy for a direction is
   default-deny for that direction**, so one new ingress policy denies all other ingress to
   the pods it selects.
3. **Check both ends.** Egress must be allowed on the client **and** ingress on the server; a
   one-sided rule fails exactly like no rule.
4. **Check the selectors match.** Compare `podSelector` with the pod labels (`resource_spec` on
   the pod). A renamed label leaves a policy selecting nothing or the wrong pods. A
   `namespaceSelector` matches namespace **labels**; the immutable
   `kubernetes.io/metadata.name` label is on every namespace for selecting by name.
5. **Check ports.** Policies match the pod's port (`targetPort`), not the Service port.
6. **Verify DNS separately.** Default-deny egress without a port-53 rule breaks resolution
   first, and every later symptom misleads; see the DNS playbook.
7. **Name the change.** `what_changed` on the namespace's GitOps owner: a new policy or a label
   change usually lands just before.
8. **By hand, test bypassing the app:** `nc -zv <svc>.<ns>.svc.cluster.local <port>` from the
   client pod, and from a pod in a namespace without policies.

# Common causes

- **A namespace adopted default deny** and the allow rules for existing dependencies were
  never written; everything breaks at once, metrics scraping included.
- **Egress allowed to the dependency but not to DNS** (UDP and TCP 53).
- **No ingress rule for the monitoring namespace**: `TargetDown` while the app is healthy.
- **A `namespaceSelector` on a label the source namespace lacks.**
- **A pod label rename** changing which pods a policy selects.
- **A rule on the Service port** when traffic arrives on a different `targetPort`.
- **The CNI does not enforce NetworkPolicy at all**: policies exist and nothing is denied, the
  opposite failure, worth ruling out before trusting any policy.

# Resolution

- **Add the narrow allow rule** in Git, naming the port and selector, and reconcile.
- **Every default-deny namespace needs at least** DNS egress (UDP and TCP 53), ingress from
  monitoring on the metrics port, and a rule per dependency.
- **Do not delete the policy to unblock traffic.** It is a deliberate security control, and a
  "temporarily" deleted policy is rarely restored.
- **Probes are not blocked by NetworkPolicy:** traffic from the pod's own node, where the
  kubelet probes from, is always allowed. CNI host or cluster-wide policies are the exception.

# Not covered

- **CNI-specific policy CRDs** (CiliumNetworkPolicy, Calico GlobalNetworkPolicy) and mesh
  authorization policies, which add layers `NetworkPolicy` does not show.
- **Cloud security groups, firewalls and node-level rules.**
- **DNS failures in general**: only the port-53 case is here.
- **Service mesh mTLS failures**, which drop traffic for other reasons.
- Designing a namespace's policy set.
