---
type: Playbook
title: Node autoscaler fails to provision capacity so pods stay Pending
description: Pods stay Pending for lack of capacity and no node ever appears, because the autoscaler decided it could not provision - no instance type satisfies the pod, a NodePool or node group limit is reached, or the cloud API refused with insufficient capacity or a quota error. The scheduler's FailedScheduling event never explains this; the autoscaler's own pod events (Karpenter FailedScheduling, cluster-autoscaler NotTriggerScaleUp), status and logs do.
tags: [karpenter, cluster-autoscaler, autoscaling, nodepool, nodeclaim, nodeclass, provisioner, node-group, capacity, instance-type, spot, quota, limits, insufficient-capacity, FailedScheduling, pending, unschedulable, KubePodNotReady, KubeDeploymentReplicasMismatch, KubeStatefulSetReplicasMismatch]
timestamp: "2026-08-03"
status: active
last_validated: "2026-08-03"
---

# Symptom

Pods sit `Pending` with a `FailedScheduling` event reporting a capacity shortage
(`Insufficient cpu`, `Insufficient memory`), and **no new node ever appears**.

That second half is what makes this its own failure. The scheduler has no visibility into
provisioning, so its event repeats the same shortage forever and never says why capacity was
not added. The decision — and the reason for it — comes from the autoscaler: the events it
writes on the pod, its own status, and its logs.

Neither Karpenter nor cluster-autoscaler ships an upstream alert bundle. What fires is the
generic workload mixin (`KubePodNotReady`, `KubeDeploymentReplicasMismatch`) plus whatever
local rules you have over the autoscaler's metrics; names like `KarpenterProvisioningFailed`
are a local convention, not a standard.

# Investigate

1. **First check the autoscaler was even asked to act.** Read the `FailedScheduling` tally.
   If the reason is a taint, a `nodeSelector`, an affinity, or a spread constraint rather than
   `Insufficient <resource>`, a new node would not have been eligible either — the autoscaler
   is correct to do nothing and the fix is on the pod. That is the unschedulable playbook,
   not this one.
2. Read the decision the autoscaler recorded around the pod's Pending timestamp:
   - **Karpenter** — `kubectl -n <karpenter-ns> logs deploy/karpenter`. Each provisioning
     attempt logs why it produced no NodeClaim; the decisive line reports that no instance
     type satisfied the pod's resources and requirements.
   - **Cluster-autoscaler** — the `cluster-autoscaler-status` ConfigMap it maintains in its
     own namespace holds per-node-group state and the last scale-up decision (the name and
     namespace are configurable). Its deployment logs carry the cloud provider's errors and
     the `max node group size reached` / no-expansion-option decisions.
3. **Karpenter — are the provisioning objects themselves healthy?**
   `kubectl get nodepool`, `kubectl get nodeclaim`, and the NodeClass kind your provider
   installs. A NodePool whose NodeClass is not Ready provisions nothing and is completely
   silent from the pod's side. (The `Provisioner` → `NodePool` and `Machine` → `NodeClaim`
   rename landed in Karpenter v0.32 with the v1beta1 APIs, which v1.0 later promoted to v1;
   installs older than that show the older kinds.)
4. **Karpenter — a NodeClaim that exists is a different failure from no NodeClaim at all.**
   `kubectl describe nodeclaim <name>`:
   - `Launched=False` — the cloud API refused the instance. Capacity, quota, permissions, or
     an invalid NodeClass — subnet, image, or launch configuration.
   - `Launched=True, Registered=False` — the machine booted and never joined the cluster.
     Bootstrap data, security groups, cluster endpoint, or node identity. Nothing about this
     is a capacity problem, and treating it as one wastes the incident.
5. Check the limits **you** set before blaming the cloud: a NodePool's `.spec.limits`, or a
   node group's max size. Hitting your own cap is indistinguishable from a cloud shortage
   when viewed from the pod, and it is far more common.
6. Intersect the pod's requirements with the pool's. The two are combined, not merged: a pod
   demanding an architecture, a zone, or a capacity type the pool does not offer yields an
   empty set of viable instance types and therefore no node — with no error on either object.
7. Only now look at the cloud. Insufficient-capacity for one instance type in one zone is
   real, common, and transient; quotas on the account, project, or subscription (vCPU per
   family, addresses, volumes) are real and not transient. A pool restricted to a single
   instance family has nothing to fall back to when its type is unavailable.

# Common causes

- The NodePool limit or node group maximum is reached — your own cap, working as configured.
- Pod requirements and pool requirements do not intersect: an `arm64` pod against an amd64-only
  pool, a zone the pool does not cover, or a pod that cannot run on spot in a spot-only pool.
- The pod requests more of a resource than the largest permitted instance type provides. No
  amount of scaling can satisfy a request bigger than any allowed machine.
- Cloud insufficient-capacity for the requested type and zone. Karpenter marks that type
  unavailable for a short window and tries alternatives — if the pool allows only one family,
  there are no alternatives.
- A quota exhausted on the account, project, or subscription, or in one region (vCPU,
  addresses, volumes, network interfaces).
- An invalid NodeClass or launch configuration: a deleted subnet, an image that no longer
  exists, a renamed firewall rule, a node identity missing permissions. The field names are
  provider-specific; the failure is not.
- Instances launch and never register: wrong cluster endpoint or CA in the bootstrap data, a
  firewall rule blocking the API server, or the node identity not authorised to join.
- The autoscaler is itself down, unauthenticated, or stuck on leader election. Nothing scales
  anywhere, which is the cluster-wide version of this symptom.
- Consolidation or disruption removing nodes as fast as they are added. The tell here is
  churn, not absence — nodes appear and vanish.

# Resolution

- Match the fix to the recorded decision. Raising limits by reflex is the most common wrong
  move, and it silently doubles spend when the real problem was an empty requirement
  intersection.
- **Widen the pool** when the intersection is empty — more instance families, more zones, an
  on-demand fallback alongside spot. Breadth is the single most effective defence against
  capacity errors, and it costs nothing until it is needed.
- Raise your own limits deliberately when you are genuinely at your own cap. That cap exists
  to bound spend; moving it is a decision, not a fix.
- Reduce a request that exceeds the largest permitted instance. That is a workload change and
  no infrastructure change substitutes for it.
- Repair an invalid NodeClass in Git — subnet, image, firewall rule, node identity.
- For registration failures the Node object never exists, so cluster-side debugging has
  nothing to look at. The evidence is the instance's own boot and kubelet logs.
- Manually adding a node, or scaling a static node group, unblocks the workload while you fix
  the pool. That is a stopgap and it will drift out of Git — remove it in the same incident.

# Not covered

- **Reading a `FailedScheduling` tally, and every non-capacity reason a pod stays Pending** —
  taints, selectors, affinity, spread constraints, quotas. See the pod-unschedulable playbook;
  if the tally says any of those, provisioning is not your problem.
- **`volume node affinity conflict`** and zonal storage constraints, which also keep a pod
  Pending and have their own playbook.
- **Node pool architecture, cost strategy, spot interruption handling, and right-sizing.**
- **Consolidation, drift, expiry, and disruption-budget semantics** during node removal.
- **Cloud quota-increase processes** and capacity reservations.
- **Nodes that registered and then went NotReady** — the node-health playbook. Here the node
  never arrived.
- **Pods that land on a fresh node and then fail** — image pull, sandbox creation, IP
  exhaustion. Capacity worked; something after it did not.
