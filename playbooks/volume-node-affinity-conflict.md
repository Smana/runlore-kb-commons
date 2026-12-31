---
type: Playbook
title: Pod Pending with FailedScheduling "volume node affinity conflict" on a Bound PVC
description: A pod with a Bound PVC cannot be scheduled and FailedScheduling reports "node(s) had volume node affinity conflict", because the zonal or node-local volume lives where no eligible node is, typically after a node replacement, a zone capacity loss or a new placement rule.
tags: [storage, pvc, persistentvolume, scheduling, topology, zone, node-affinity, volume-node-affinity-conflict, local-volume, FailedScheduling, WaitForFirstConsumer, Immediate, nodeAffinity, statefulset, KubePodNotReady, KubeStatefulSetReplicasMismatch]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

A pod stays `Pending` with a `FailedScheduling` event containing
`node(s) had volume node affinity conflict`, then `KubePodNotReady` and
`KubeStatefulSetReplicasMismatch`. Unlike an unbound PVC, **the PVC is `Bound`**: the volume
exists, just somewhere the pod cannot be placed. It typically follows a node replacement, a
zone losing capacity, or a StatefulSet pod being rescheduled.

# Investigate

1. **Confirm the PVC is Bound.** `resource_spec` on the PVC; Pending means the PVC pending
   playbook instead.
2. **Read the PV's topology constraint**, the one being violated. `resource_spec` on the PV:
   `.spec.nodeAffinity` pins a zone (`topology.kubernetes.io/zone`), a region, or a single node
   (`kubernetes.io/hostname`) for local volumes.
3. **Is any eligible node in that zone?** `list_resources` for Nodes and `resource_spec` on
   candidates (labels, taints, `unschedulable`), or `query_metrics` on `kube_node_labels`. A
   fully tainted or cordoned zone looks identical to an empty one from the pod.
4. **Read the pod's other placement rules.** `resource_spec` on the workload: `nodeSelector`,
   affinity, tolerations, `topologySpreadConstraints`. The conflict is often a *new* placement
   rule against an old volume; `what_changed` shows it.
5. **For a single-node PV**, `resource_spec` on that node. A local volume whose node is gone
   cannot be fixed by scheduling.
6. **Is an autoscaler failing to add a node there?** `kube_events` on the pod for Karpenter or
   cluster-autoscaler decisions; the autoscaler playbook if it is refusing.

# Common causes

- **The node holding a `local` or host-path volume** was drained, replaced or removed, which
  autoscaling and node upgrades do routinely.
- **No schedulable capacity in the volume's zone**: the autoscaler cannot add a node there or
  the instance type is unavailable.
- **A placement rule added later** that conflicts with the volume's zone (a node pool that
  exists in one zone while the volume is in another).
- **Every node in the zone cordoned, tainted or NotReady.**
- **`volumeBindingMode: Immediate`**, which provisioned the volume in a zone chosen before the
  pod's constraints were known.
- **A multi-zone StatefulSet** where each replica's volume anchors it to a zone, and one zone is
  unavailable.

# Resolution

- **Restore a node in the volume's zone**: uncordon, remove the unintended taint, or let the
  autoscaler bring capacity back. This keeps the data where it is.
- **Remove or widen the conflicting pod constraint** if that is what changed; the volume did not
  move, the policy did.
- **For a genuinely lost local volume**, the data went with the node. Recreating the PVC so the
  workload reprovisions is destructive and permanent: do it only once the data is confirmed
  disposable or restorable from backup.
- **Longer term**, use `volumeBindingMode: WaitForFirstConsumer` on zonal classes and avoid
  `local` volumes for workloads that must survive node replacement.

# Not covered

- **Unbound PVCs**: the PVC pending playbook.
- **Attach failures on a schedulable node** (`FailedAttachVolume`, `Multi-Attach error`).
- **Pods unschedulable for reasons with no volume involved**: the unschedulable playbook.
- **Data recovery** from a lost node or deleted volume.
- Zonal versus regional storage class choice, and autoscaler zone configuration.
