---
type: Playbook
title: Pod stuck Pending with FailedScheduling, 0/N nodes are available
description: A pod stays Pending with a FailedScheduling event tallying why each node was rejected (Insufficient cpu or memory, untolerated taint, node affinity/selector mismatch, topology spread, Too many pods, unschedulable), so the rollout stalls and replicas never reach the desired count.
tags: [scheduling, pod, pending, unschedulable, FailedScheduling, Insufficient-cpu, Insufficient-memory, taint, toleration, nodeSelector, affinity, anti-affinity, topologySpreadConstraints, SchedulingGated, Too-many-pods, preemption, cordon, KubePodNotReady, KubeDeploymentReplicasMismatch, KubeStatefulSetReplicasMismatch, KubeDaemonSetNotScheduled]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

The pod is `Pending` with no node assigned. `KubeDeploymentReplicasMismatch` or
`KubeStatefulSetReplicasMismatch` fires because the desired count is never reached
(`KubeDaemonSetNotScheduled` for DaemonSets). One `FailedScheduling` event carries the answer,
a tally of **why each node was rejected** that adds up to the cluster size:

```
0/12 nodes are available: 5 Insufficient cpu, 4 node(s) had untolerated taint {dedicated: gpu},
3 node(s) didn't match Pod's node affinity/selector. preemption: 0/12 nodes are available: ...
```

A pod whose status reads `SchedulingGated` has no such event: a `schedulingGates` entry holds it
back until whatever controller owns the gate removes it.

# Investigate

1. **Read the tally and classify it.** `kube_events` (object = the pod) or `pod_status`:
   - `Insufficient cpu`, `Insufficient memory`, `Insufficient <extended-resource>`: capacity
     against **requests**.
   - `Too many pods`: nodes at their `maxPods`.
   - `had untolerated taint {...}`: the taint is named; the pod lacks the toleration.
   - `didn't match Pod's node affinity/selector`: no node carries the label.
   - `had volume node affinity conflict`: storage topology; its own playbook.
   - `didn't match pod topology spread constraints` or `didn't match pod anti-affinity rules`.
   - `node(s) were unschedulable`: nodes are cordoned.
   - `pod has unbound immediate PersistentVolumeClaims`: the PVC pending playbook.
2. **Check requests against headroom.** `resource_spec` on the pod and on a candidate Node
   (`allocatable`); `query_metrics` on `kube_node_status_allocatable` against summed
   `kube_pod_container_resource_requests`. A request larger than any node's allocatable never
   schedules however many nodes exist.
3. **Check the selector matches something.** `list_resources` for Nodes, or by hand
   `kubectl get nodes -l <selector>`; an empty result is the whole story.
4. **Is an autoscaler meant to add a node?** The same events show Karpenter `Nominated` or its
   own `FailedScheduling`, or cluster-autoscaler `TriggeredScaleUp` / `NotTriggerScaleUp`.
   `Insufficient <resource>` with no node ever appearing is the autoscaler playbook.
5. **Name the change.** `what_changed` on the workload: a chart default that raised requests, a
   new `nodeSelector`, a spread constraint, a taint added to a node pool.
6. **Check namespace defaults.** `resource_spec` on the `LimitRange`: a default can inflate
   requests beyond any node. A ResourceQuota blocks pod creation, not scheduling (see the
   rollout-stuck playbook).

# Common causes

- **Requests raised** (often by a chart default) beyond what current node sizes hold.
- **The cluster is at capacity and nothing adds nodes**: the autoscaler playbook.
- **A `nodeSelector` or affinity** naming a renamed label or a removed node pool.
- **Taints added to a pool** without matching tolerations on the workloads that belong there.
- **`topologySpreadConstraints` with `DoNotSchedule`** and fewer eligible domains than replicas:
  the last replicas stay Pending by design.
- **Required anti-affinity** of one replica per node with more replicas than nodes.
- **Nodes cordoned for maintenance** and never uncordoned.

# Resolution

- **Match the fix to the tally:**
  - Capacity: lower requests to a measured value, or add nodes or raise the autoscaler bound.
  - Taint: add the toleration in Git, or remove an unintended taint.
  - Selector or affinity: correct the label or restore the node pool.
  - Spread: relax to `ScheduleAnyway`, or add eligible domains.
  - Cordoned nodes: uncordon once maintenance is done.
- **Prefer fixing an unmeasured request** over adding capacity; oversized requests waste
  capacity permanently.
- **Re-read the event after the change**; the tally shifts to what still blocks.

# Not covered

- **`volume node affinity conflict`** and **unbound PVCs**: their own playbooks.
- **Pods that scheduled and then failed** (crash loops, image pulls, sandbox errors).
- **Why the autoscaler declined to provision**: the autoscaler playbook.
- **Right-sizing requests** for a specific workload.
- Priority and preemption design.
