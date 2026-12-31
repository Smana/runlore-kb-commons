---
type: Playbook
title: Node MemoryPressure evicting pods with "The node was low on resource memory"
description: A node reports MemoryPressure and the kubelet evicts pods (The node was low on resource memory), ranking them by usage above request and priority, so healthy pods with small requests die for a neighbour that overcommitted the node; KubeNodePressure, KubeNodeEviction or NodeMemoryHighUtilization fire.
tags: [node, memory, pressure, MemoryPressure, eviction, Evicted, EvictionThresholdMet, SystemOOM, overcommit, requests, limits, qos, BestEffort, Burstable, Guaranteed, kube-reserved, system-reserved, KubeNodePressure, KubeNodeEviction, NodeMemoryHighUtilization, KubePodNotReady, KubeDeploymentReplicasMismatch]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

Pods on one node show `Status: Evicted` with `The node was low on resource: memory`, the node
reports `MemoryPressure=True` and carries the `node.kubernetes.io/memory-pressure:NoSchedule`
taint. `KubeNodePressure` and `KubeNodeEviction` (kubernetes-mixin) fire, often with
`NodeMemoryHighUtilization` (node-exporter) and replica mismatches on the victims' workloads.

**The evicted pod is usually not the culprit.** The kubelet ranks pods by whether usage exceeds
the memory *request*, then by Pod Priority, then by usage relative to the request, so a pod with
a small or missing request dies to make room for the neighbour that consumed the node.
Node-pressure eviction ignores PodDisruptionBudgets, and at a hard threshold (default
`memory.available<100Mi`) uses a 0s grace period. If memory runs out faster than the kubelet
reacts, the kernel OOM killer acts instead and the node records `SystemOOM`.

# Investigate

1. **Confirm the condition and timing.** `resource_spec` on the Node (conditions, taints) and
   `kube_events` (object = the node): `EvictionThresholdMet`, `SystemOOM`, and the evictions.
2. **Rank real consumption on that node.** `query_metrics` on
   `sum by (namespace, pod) (container_memory_working_set_bytes{node="<node>",container!=""})`.
   The top consumer is the subject of the investigation, not the victim. Keep
   `container!=""`: cadvisor also exports a pod-level series with `container=""`, which a sum
   counts twice, and two kube-state-metrics replicas double `kube_*` series the same way. No
   pod, and no sum of pods, can exceed `node_memory_MemTotal_bytes`; if one does, the query is
   wrong. Whether the node itself ran out is `node_memory_MemAvailable_bytes`, and a fast
   allocation can exhaust it between two scrapes.
3. **Compare consumption with requests.** `query_metrics` on
   `kube_pod_container_resource_requests{resource="memory",node="<node>"}`, or by hand
   `kubectl describe node <node>` (allocated resources). Requests summing well below capacity
   while usage is at capacity means the node is overcommitted by design.
4. **Check QoS classes.** `pod_status` or `resource_spec` show `.status.qosClass`. A pod with no
   memory request exceeds it with any usage, so it ranks first for eviction.
5. **Is this node different from its peers?** A larger workload landed here, a DaemonSet is
   heavier, or `kube-reserved` and `system-reserved` are unset so the kubelet and runtime
   compete with pods.
6. **Find the step change.** `query_metrics_range` on the top consumer, then `what_changed` on
   its workload.

# Common causes

- **A limit far above the request** on a node that could never honour the limit: the scheduler
  only looks at requests.
- **`BestEffort` pods** (no requests) accumulating until the node saturates.
- **A DaemonSet whose usage scales with node size** but whose request is a fixed small number.
- **Unset or small node reservations**, so the kubelet evicts late and hard.
- **A leak in one workload** that reaches node capacity before its own limit, or has none.
- **The autoscaler cannot add nodes**, so pressure concentrates.

# Resolution

- **Set or raise memory requests on the real consumer** so the scheduler stops overcommitting
  the node. Requests schedule pods; limits only bound them.
- **Bring requests and limits together for critical workloads**: a `Guaranteed` pod is evicted
  last.
- **If pressure is live**, cordon the node and move the top consumer off it, rather than letting
  the kubelet kill arbitrary neighbours.
- **Configure `kube-reserved` and `system-reserved`** so the kubelet always has headroom.
- **Add capacity** if aggregate demand is legitimate, and say it is a sizing outcome.

# Not covered

- **Container OOMKills at the container's own limit** (`OOMKilled`, exit 137, node fine): the
  OOMKilled playbook.
- **Disk pressure eviction**: same mechanism, different cause.
- **Nodes going NotReady** outright.
- **Profiling the consuming application.**
- Capacity planning and kubelet eviction threshold tuning.
