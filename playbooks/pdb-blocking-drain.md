---
type: Playbook
title: Node drain stuck on "Cannot evict pod as it would violate the pod's disruption budget" (PDB at zero)
description: A node drain, node group upgrade or Karpenter disruption never finishes because evictions return 429 (Cannot evict pod as it would violate the pod's disruption budget), since a PodDisruptionBudget has disruptionsAllowed 0 (unhealthy pods, maxUnavailable 0, minAvailable equal to replicas, a single replica) or several PDBs select one pod; KubePdbNotEnoughHealthyPods fires and upgrades fail with PodEvictionFailure or FailedDraining.
tags: [pdb, poddisruptionbudget, drain, eviction, 429, disruptionsAllowed, minAvailable, maxUnavailable, unhealthyPodEvictionPolicy, AlwaysAllow, cordon, node-upgrade, karpenter, FailedDraining, DisruptionBlocked, PodEvictionFailure, cluster-autoscaler, safe-to-evict, KubePdbNotEnoughHealthyPods]
timestamp: "2026-12-31"
status: active
last_validated: "2026-12-31"
---

# Symptom

`kubectl drain` loops on
`error when evicting pods/"<pod>" -n "<ns>" (will retry after 5s): Cannot evict pod as it would violate the pod's disruption budget.`
The Eviction API returns **429** while the PDB allows no disruption, and **500** when more than
one PDB selects the pod. The node stays cordoned with the pod on it. The same block shows up as:

- Karpenter: node event `FailedDraining` (`Failed to drain node, ... evicting pod violates a
  PDB`) and `DisruptionBlocked` on candidates.
- A managed node group upgrade failing with `PodEvictionFailure` after its drain timeout
  (15 minutes on EKS).
- cluster-autoscaler not scaling down a node it would otherwise remove.

`KubePdbNotEnoughHealthyPods` (kubernetes-mixin) fires when a PDB has fewer healthy pods than it
requires.

# Investigate

1. **Find the PDB and its numbers.** `list_resources` and `resource_spec` for
   `PodDisruptionBudget` in the pod's namespace: `minAvailable` or `maxUnavailable`, and status
   `currentHealthy`, `desiredHealthy`, `disruptionsAllowed`, `expectedPods`. `query_metrics` on
   `kube_poddisruptionbudget_status_pod_disruptions_allowed == 0` lists every blocking PDB in
   the cluster.
2. **Why is `disruptionsAllowed` 0?**
   - **By construction**: `maxUnavailable: 0`, `minAvailable: 100%`, or `minAvailable` equal to
     the replica count (including any single-replica workload with `minAvailable: 1`). The drain
     can never complete.
   - **Because pods are unhealthy**: some selected pods are not Ready, so the budget is already
     spent. `pod_status` on the selected pods; they have their own failure to fix.
3. **Several PDBs on one pod?** Overlapping selectors make eviction fail with 500 whatever each
   allows.
4. **Read the unhealthy pod policy.** `spec.unhealthyPodEvictionPolicy`: `IfHealthyBudget` (the
   default) refuses to evict even a crash-looping pod while the budget is spent; `AlwaysAllow`
   lets unhealthy pods go.
5. **Who is draining, and on what clock?** `kube_events` on the node: Karpenter events, upgrade
   activity. `cloud_resource_health` on the node group shows a failed update. Karpenter's NodePool
   `terminationGracePeriod`, when set, deletes remaining pods at its deadline and bypasses the
   PDB.
6. **Other blockers that look the same**: the `karpenter.sh/do-not-disrupt` annotation, the
   cluster-autoscaler `cluster-autoscaler.kubernetes.io/safe-to-evict: "false"` annotation, a
   pod with local storage or no controller.

# Common causes

- **A single-replica workload with `minAvailable: 1`**, or `maxUnavailable: 0`.
- **Unhealthy pods consuming the budget** under the default `IfHealthyBudget` policy.
- **A PDB whose selector matches more pods than intended**, or two PDBs on the same pods.
- **All replicas on the nodes being drained at once**, so evicting any one breaks the budget.
- **Replacement pods that cannot schedule** (no capacity, zonal volume), so the budget never
  recovers.

# Resolution

- **Fix unhealthy pods first** if they are what spent the budget; the drain proceeds by itself.
- **Scale the workload up** so the budget has room, or let replacement pods schedule elsewhere.
- **Correct the PDB in Git**: `maxUnavailable: 1` for most stateless workloads, no PDB on a
  single replica that tolerates a restart, and `unhealthyPodEvictionPolicy: AlwaysAllow`, which
  the Kubernetes docs recommend for drains.
- **Bypassing the budget** (`kubectl drain --disable-eviction`, deleting the pod, a forced node
  group update) deletes pods regardless of availability. Use it only after deciding the workload
  can take the outage, and say so in the incident.

# Not covered

- **Node-pressure eviction**, which ignores PDBs entirely: the memory and disk pressure
  playbooks.
- **Designing PDBs for quorum-based systems** (databases, consensus clusters).
- **Karpenter disruption budgets** on the NodePool, a separate mechanism with the same purpose.
- **Pods stuck Terminating** after eviction succeeded (finalizers, unreachable kubelet): the
  node-notready playbook covers the shutdown case.
- Node upgrade strategy for a managed node group.
