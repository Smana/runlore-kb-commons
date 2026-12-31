---
type: Playbook
title: Node NotReady or Unknown (NodeStatusUnknown), its pods stranded until the unreachable taint evicts them
description: KubeNodeNotReady, KubeNodeUnreachable or KubeletDown fires because a node stopped reporting Ready (kubelet silent, container runtime down, CNI not ready, instance failed); its pods keep showing Running for the 300s toleration before eviction, and StatefulSet pods stay Terminating.
tags: [node, kubelet, NotReady, Unknown, NodeStatusUnknown, unreachable, taint, eviction, lease, containerd, NetworkPluginNotReady, out-of-service, instance-status, KubeNodeNotReady, KubeNodeUnreachable, KubeletDown, KubeNodeReadinessFlapping, KubePodNotReady]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

`KubeNodeNotReady`, `KubeNodeUnreachable` or `KubeletDown` (kubernetes-mixin) fires and the node
shows `NotReady` or `Unknown`. Its pods are **not** rescheduled at once: the node is tainted
`node.kubernetes.io/unreachable` (or `not-ready`), and pods with the default tolerations wait
out `tolerationSeconds` (300s) first. During that window they show `Running` while traffic to
them is blackholed. `KubeNodeReadinessFlapping` is worse: the node oscillates and workloads are
evicted onto it again and again.

# Investigate

1. **Read the conditions.** `resource_spec` on the Node. `Ready=Unknown` with
   `NodeStatusUnknown` means the kubelet stopped reporting; `Ready=False` with a message means
   it is alive and refusing (runtime down, `NetworkPluginNotReady`, pressure). Check
   `MemoryPressure`, `DiskPressure` and `PIDPressure` too.
2. **Fix the start time from the Lease.** The kubelet renews its Lease in `kube-node-lease`
   every 10s but posts node status only every 5 minutes when nothing changes, so
   `resource_spec` on `Lease <node>` (`.spec.renewTime`) dates the incident, not
   `LastHeartbeatTime`.
3. **One node or several?** `query_metrics` on
   `kube_node_status_condition{condition="Ready",status="true"} == 0`. One node is a node
   incident; several at once is an infrastructure or control-plane incident.
4. **Look for a pattern** across affected nodes: pool, zone, instance type, node image version,
   age. Patterns point at the cause faster than one node's logs.
5. **Ask the cloud about the instance.** The Node's `spec.providerID` carries the instance id;
   `cloud_resource_health` with it returns instance and system status checks, and on a managed
   node group its health issues. `cloud_what_changed` on the instance shows a termination or
   stop call.
6. **Read the node's events.** `kube_events` (object = the node): `NodeNotReady`, kubelet
   restarts, `Rebooted`, `SystemOOM`.
7. **List what is stranded.** `pod_status` for pods on that node: singletons, local PVs,
   StatefulSet members.

# Common causes

- **Resource exhaustion starving the kubelet** (memory, PIDs, disk).
- **Container runtime crashed or hung**: the host is fine, the kubelet cannot report.
- **CNI not initialised** on a freshly joined node (`NetworkPluginNotReady`).
- **The instance failed or vanished**: status check failure, hardware fault, spot reclaim,
  terminated by hand.
- **Network partition** to the API server, or expired kubelet client certificates.
- **Planned replacement**: autoscaler scale-down or a rolling node upgrade working as designed.

# Resolution

- **Establish planned versus unplanned first.** A node being replaced needs no action.
- **Unplanned single node:** drain it (`kubectl drain <node> --ignore-daemonsets`) to move
  workloads now rather than waiting out the toleration, then replace it. On managed pools,
  replacement beats repair.
- **Restore the runtime or CNI** if the node is reachable and the condition names one.
- **Several nodes:** stop treating nodes; look at the control plane, the CNI DaemonSet, the node
  image version or the provider's status.
- **StatefulSet pods do not move on their own**: on a shut-down node they stay `Terminating` and
  their volumes stay attached. Once the node is confirmed powered off, the
  `node.kubernetes.io/out-of-service=nodeshutdown:NoExecute` taint force-deletes them and
  detaches the volumes; remove the taint after recovery.
- **Next time:** `topologySpreadConstraints` and PodDisruptionBudgets bound what one node's loss
  costs.

# Not covered

- **Memory or disk pressure while the node stays Ready**: their own playbooks.
- **Pods Pending for lack of room**: the unschedulable and autoscaler playbooks.
- **Host OS, kernel and hardware debugging.**
- **Control-plane and etcd health**, which can look like many nodes NotReady.
- Spot interruption handling and tuning `tolerationSeconds`.
