---
type: Playbook
title: Karpenter or cluster-autoscaler fails to provision a node, pods stay Pending with Insufficient cpu or memory
description: Pods stay Pending with FailedScheduling Insufficient cpu or memory and no node appears, because the autoscaler decided it could not provision (no instance type satisfies the pod, a NodePool or node group limit reached, cloud InsufficientInstanceCapacity or quota) or the node launched and never registered. The autoscaler's pod events (Karpenter FailedScheduling, cluster-autoscaler NotTriggerScaleUp), NodeClaim conditions and logs carry the reason.
tags: [karpenter, cluster-autoscaler, autoscaling, nodepool, nodeclaim, nodeclass, node-group, capacity, instance-type, spot, quota, limits, InsufficientInstanceCapacity, NoCompatibleInstanceTypes, NotTriggerScaleUp, TriggeredScaleUp, Nominated, FailedScheduling, Launched, Registered, pending, unschedulable, KubePodNotReady, KubeDeploymentReplicasMismatch, KubeStatefulSetReplicasMismatch]
timestamp: "2026-08-03"
status: active
last_validated: "2026-12-31"
---

# Symptom

Pods sit `Pending` with a scheduler `FailedScheduling` event reporting `Insufficient cpu` or
`Insufficient memory`, and **no new node appears**. The scheduler cannot see provisioning, so
its event repeats the shortage forever. The decision and its reason come from the autoscaler:

- **Karpenter** writes `Nominated` (`Pod should schedule on: nodeclaim/<name>`) when it plans a
  node, and its own Warning `FailedScheduling` (`Failed to schedule pod, <reason>`) when it
  cannot; a NodePool whose requirements leave nothing reports `NoCompatibleInstanceTypes`.
- **cluster-autoscaler** writes `TriggeredScaleUp` or `NotTriggerScaleUp` on the pod.

Neither ships alert rules; what fires is `KubePodNotReady` and `KubeDeploymentReplicasMismatch`.

# Investigate

1. **Was the autoscaler even asked?** `kube_events` (object = the pod). If the scheduler's
   reason is a taint, `nodeSelector`, affinity or spread constraint rather than
   `Insufficient <resource>`, a new node would not fit either; that is the unschedulable
   playbook.
2. **Read the autoscaler's decision** in the same events: `Nominated` with no node following
   means a NodeClaim exists (step 4); Karpenter `FailedScheduling` or `NotTriggerScaleUp`
   carries the reason. `pod_logs` in the autoscaler's namespace, if it is in
   `investigation.pod_log_namespaces`, has the detail:
   - Karpenter: `no instance type met the scheduling requirements or had a required offering`,
     `skipping, nodepool requirements filtered out all instance types`, or
     `Could not launch node ... with fleet error(s)` and `InsufficientInstanceCapacity`.
   - cluster-autoscaler: `max node group size reached`; per-group state in the
     `cluster-autoscaler-status` ConfigMap (`resource_spec`).
3. **Karpenter: are NodePool and NodeClass Ready?** `resource_spec` on the `NodePool` and its
   NodeClass. A NodeClass that is not Ready provisions nothing and is silent from the pod.
4. **Karpenter: NodeClaim exists but no node.** `resource_spec` and `kube_events` on the
   `NodeClaim`:
   - `Launched=False`: the cloud API refused (capacity, quota, permissions, invalid subnet or
     image). `cloud_what_changed` with `failed_only=true` shows the rejected launch calls.
   - `Launched=True, Registered=False`: the machine booted and never joined (bootstrap data,
     security groups, cluster endpoint, node identity). Not a capacity problem.
5. **cluster-autoscaler: read the node group.** `cloud_resource_health` on the node group or
   Auto Scaling group lists recent scaling activities with the cloud's failure message.
6. **Check your own caps first.** NodePool `.spec.limits` or the node group's maximum. Hitting
   your own cap looks identical to a cloud shortage from the pod, and is far more common.
7. **Intersect the pod's requirements with the pool's.** A pod demanding an architecture, zone
   or capacity type the pool does not offer leaves no viable instance type and no node.

# Common causes

- **NodePool limit or node group maximum reached**: your own cap, working as configured.
- **Requirements that do not intersect**: an `arm64` pod against an amd64-only pool, an
  uncovered zone, an on-demand-only pod in a spot-only pool.
- **A request larger than the largest permitted instance type.**
- **Cloud `InsufficientInstanceCapacity`** for one type and zone. Karpenter tries alternatives;
  a pool limited to one family has none.
- **An account or regional quota** (vCPU per family, addresses, volumes).
- **An invalid NodeClass or launch configuration**: deleted subnet, retired image, missing
  node-role permission.
- **Instances that never register**: wrong endpoint or CA in bootstrap data, blocked API server
  access, node identity not authorised to join.
- **The autoscaler itself down** or stuck on leader election: nothing scales anywhere.

# Resolution

- **Match the fix to the recorded decision.** Raising limits by reflex is the most common
  wrong move and silently raises spend when the requirement intersection was empty.
- **Widen the pool** when the intersection is empty: more instance families, more zones, an
  on-demand fallback alongside spot.
- **Raise your own limit deliberately** when you are genuinely at it; the cap bounds spend.
- **Reduce a request** that exceeds the largest permitted instance.
- **Repair the NodeClass in Git**: subnet, image, security group, node role.
- **For registration failures** there is no Node object; the evidence is the instance's boot
  and kubelet logs.
- **A manually added node or scaled static group** unblocks the workload; remove it in the same
  incident, it drifts out of Git.

# Not covered

- **Non-capacity `FailedScheduling` reasons**: the unschedulable playbook.
- **`volume node affinity conflict`**: its own playbook.
- **Pool architecture, cost strategy and spot interruption handling.**
- **Consolidation, drift, expiry and disruption budgets** during node removal.
- **Nodes that registered and then went NotReady**: the node-notready playbook.
- **Pods that land and then fail** (image pull, sandbox, IP exhaustion).
