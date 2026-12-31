---
type: Playbook
title: Pod stuck ContainerCreating with FailedCreatePodSandBox because the CNI has no IP address to allocate
description: A pod is scheduled onto a node but stays ContainerCreating with repeated FailedCreatePodSandBox events whose CNI error says no addresses are available, because the node's IPAM pool, the cluster pod range or the cloud subnet is exhausted; usually node-scoped, so the same workload runs fine elsewhere.
tags: [network, cni, ipam, ip-exhaustion, address-pool, ContainerCreating, FailedCreatePodSandBox, sandbox, cilium, calico, aws-vpc-cni, podCIDR, maxPods, subnet, prefix-delegation, daemonset, KubeContainerWaiting, KubePodNotReady, KubeDaemonSetRolloutStuck, KubeDeploymentReplicasMismatch]
timestamp: "2026-08-03"
status: active
last_validated: "2026-12-31"
---

# Symptom

The pod is `ContainerCreating` **with a node already assigned**: the scheduler succeeded and the
kubelet cannot create the pod sandbox. That one detail separates this from every scheduling
failure. Pod events repeat `FailedCreatePodSandBox` on a backoff, each ending in the CNI
plugin's error. Wording varies by plugin; the substance is "no address to hand out":

```
failed to setup network for sandbox ...: no IP addresses available in range
... no IPs currently available on the node
... failed to assign an IP address to container
```

No upstream alert names it. `KubeContainerWaiting` (after an hour), `KubePodNotReady` and,
for a DaemonSet pod, `KubeDaemonSetRolloutStuck` fire later.

# Investigate

1. **Read the sandbox error verbatim.** `kube_events` (object = the pod) and `pod_status`
   (which also shows the node). It tells address exhaustion apart from other sandbox failures
   (missing plugin binary, crashed CNI agent, failing sidecar) and often names the full pool.
2. **One node or all of them?** `pod_status` across the namespace, or `query_metrics` on
   `kube_pod_status_phase` joined to `kube_pod_info` by node. A subset of nodes points at those
   nodes' pools; every node at once means the cluster range or the subnet is exhausted.
3. **Compare the node's pods to its cap.** `resource_spec` on the Node gives
   `.status.allocatable.pods`; count its non-terminated pods (`kubelet_running_pods`, or by
   hand `kubectl get pods -A --field-selector spec.nodeName=<node>,status.phase!=Succeeded,status.phase!=Failed`).
   At the cap, the CNI is reporting a sizing decision. Well under it, allocations leak or the
   per-node block is smaller than `maxPods`.
4. **Check the structural mismatch.** The addresses the plugin can supply per node must be at
   least the node's `maxPods`. When `maxPods` is larger, the kubelet accepts pods the CNI
   cannot address, and every node reaches this state under load.
5. **Read the CNI agent on that node.** `pod_status` for the agent DaemonSet pod; `pod_logs`
   if its namespace (usually `kube-system`) is in `investigation.pod_log_namespaces`. Most
   plugins expose allocated versus available through their own CRDs (`resource_spec`).
   Allocations above live pods is a leak, not a shortage.
6. **If the pool draws from a cloud subnet**, check the subnet's free addresses (on AWS,
   `AvailableIpAddressCount`). A shared subnet drains through load balancers, other node
   groups or other clusters with nothing changed on the Kubernetes side.
7. **Can the pod move?** A Deployment replica reschedules elsewhere; a DaemonSet pod, or one
   pinned by affinity or a zonal volume, cannot.

# Common causes

- **The node is full by design**: at its pod cap with its block used.
- **`maxPods` above what the plugin can supply** (interface limits, a small per-node CIDR):
  a future outage on every node.
- **Leaked addresses** from pods that terminated uncleanly or a CNI agent restart that lost
  state.
- **Cluster pod CIDR or pool exhausted** after growth or a large new node group.
- **Subnet exhausted** by things that are not this cluster.
- **High churn** (Jobs, CI runners) allocating faster than the plugin reclaims.
- **Warm-pool or prefix reservations** larger than the subnet sustains once every node claims
  its share.

# Resolution

- **Get the workload running elsewhere.** Delete the stuck pod so its controller reschedules
  it (confirm a controller owns it first; a bare Pod does not come back) and cordon the node
  while you work. For a DaemonSet pod, free an address on that node instead.
- **Reclaim leaked addresses** by restarting the CNI agent on the affected node; most plugins
  reconcile allocations against running pods on start. One node first, then verify.
- **Align the two numbers:** lower `maxPods` to what the plugin supplies, or make it supply
  more (a larger per-node block, prefix delegation, another pool).
- **Cluster-wide exhaustion needs address space**, not tuning: add a pool or subnet. A cluster
  pod CIDR usually cannot be resized in place.
- **Do not add nodes for a subnet-wide shortage**: more nodes claim more addresses.

# Not covered

- **`Pending` with `FailedScheduling`** (no node assigned): the unschedulable and autoscaler
  playbooks.
- **`ContainerCreating` from storage** (`FailedMount`, `FailedAttachVolume`).
- **Other `FailedCreatePodSandBox` causes**: crashed CNI, runtime failure, failing sidecar.
- **Traffic dropped after the pod has an address**: the NetworkPolicy and DNS playbooks.
- CNI selection, IPAM design and VPC sizing.
