---
type: Playbook
title: Pod stuck ContainerCreating because the CNI has no IP address to allocate
description: A pod is scheduled onto a node and never starts - it stays ContainerCreating with repeated FailedCreatePodSandBox events whose CNI error says no addresses are available - because the node's IPAM pool or the cluster's address range is exhausted. The shortage is usually node-scoped, so the same workload runs fine everywhere else.
tags: [network, cni, ipam, ip-exhaustion, address-pool, ContainerCreating, FailedCreatePodSandBox, sandbox, cilium, calico, aws-vpc-cni, podCIDR, maxPods, eni, subnet, daemonset, KubeContainerWaiting, KubePodNotReady, KubeDaemonSetRolloutStuck, KubeDeploymentReplicasMismatch]
timestamp: "2026-08-03"
status: active
last_validated: "2026-08-03"
---

# Symptom

`kubectl -n <ns> get pods -o wide` shows the pod `ContainerCreating` **with a node already
assigned**. That one detail separates this from every scheduling failure: the scheduler
succeeded, and the kubelet is stuck creating the pod sandbox.

`kubectl -n <ns> describe pod <pod>` shows `FailedCreatePodSandBox` warnings repeating on a
backoff, each ending in the CNI plugin's own error. The wording is plugin-specific and the
substance never is — there is no address to hand out. Shapes worth recognising:

```
failed to setup network for sandbox ...: no IP addresses available in range
... no IPs currently available on the node
... failed to assign an IP address to container
```

No upstream alert names this condition. `KubeContainerWaiting` and `KubePodNotReady` fire
after the usual delay, and `KubeDaemonSetRolloutStuck` fires when the stuck pod belongs to a
DaemonSet — which, as below, is the case that cannot resolve itself.

# Investigate

1. Read the `FailedCreatePodSandBox` message verbatim first. It distinguishes address
   exhaustion from every other sandbox failure — a missing plugin binary, a crashed CNI
   agent, an injected sidecar that cannot start — and it usually names the pool that is full.
2. **Is it one node or all of them?** `kubectl get pods -A -o wide` and look at where the
   stuck pods sit. Most plugins allocate per node, so a subset of nodes is the normal picture
   and points at that node's pool; where the pool is cluster-wide instead, the shortage
   appears everywhere at once. Every node at once means the cluster range or the underlying
   subnet is exhausted, which is a larger problem with a different fix.
3. Count what the node actually holds:
   `kubectl get pods -A --no-headers --field-selector spec.nodeName=<node>,status.phase!=Succeeded,status.phase!=Failed | wc -l`
   against `kubectl get node <node> -o jsonpath='{.status.allocatable.pods}'`. Exclude the
   terminated phases — a completed Job keeps its Pod object but holds neither a scheduling
   slot nor an address, so counting them reads a half-empty node as full. At the cap, the CNI
   is reporting a sizing decision honestly. Well under the cap with no addresses left means
   allocations are leaking, or the per-node block is smaller than the pod cap.
4. Look for the structural mismatch, because it is the cause that recurs: the addresses the
   plugin can supply per node must be at least the node's `maxPods`. When `maxPods` is larger,
   the kubelet accepts pods the CNI cannot address, and **every node eventually reaches this
   state under load**. It is invisible until a node fills up.
5. Read the CNI agent's logs on that node and its IPAM state — most plugins expose pool
   status through their own CRDs or a status command inside the agent pod. What you want is
   allocated versus available, and whether allocations exist with no live pod behind them.
   Allocation count above live pod count is a leak, not a shortage.
6. If the pool draws from a cloud subnet, check free addresses in that subnet directly. A
   shared subnet can be drained by load balancers, another node group, or another cluster
   entirely, with nothing on the Kubernetes side having changed.
7. Establish whether the stuck pod can move at all. A Deployment replica reschedules
   elsewhere if you delete it. A **DaemonSet** pod cannot, and neither can a pod pinned by
   node affinity or by an already-bound zonal volume. For those, freeing an address on that
   specific node is the only path forward.

# Common causes

- The node is at its pod capacity and its address block is exhausted by design. Nothing is
  broken; the configuration is the answer.
- `maxPods` set higher than the plugin can supply per node — an instance-type interface limit,
  or a per-node CIDR too small for the cap. A guaranteed future outage on every node.
- Addresses leaked by pods that terminated uncleanly, or by a CNI agent restart that lost its
  allocation state.
- The cluster pod CIDR or the plugin's pool is genuinely exhausted cluster-wide, usually after
  growth or after adding a large node group.
- The underlying cloud subnet has no free addresses, because it is shared with things that
  are not this cluster.
- High-churn workloads (Jobs, CI runners, short-lived tasks) allocating and releasing faster
  than the plugin reclaims, so the pool reads as full while most addresses are in cooldown.
- A warm-pool or prefix-reservation setting that reserves more addresses per node than the
  subnet can sustain once every node claims its share.

# Resolution

- **Reversible first — get the workload running elsewhere.** Delete the stuck pod so it
  reschedules; the container never started, so no in-flight work is lost — but confirm a
  controller owns it first. A bare Pod, or a Job pod that has used up its `backoffLimit`,
  does not come back when you delete it. Cordoning the affected node stops new pods landing
  on it while you work. Neither helps a DaemonSet pod: there you must free an address on that
  node, usually by evicting a pod that has no reason to be there.
- Reclaim leaked addresses by restarting the CNI agent on the affected node — most plugins
  reconcile their allocation state against running pods on start. Do one node and verify
  before doing the fleet; on some plugins this is disruptive to in-flight connections.
- The structural fix is to align the two numbers: lower `maxPods` to what the plugin can
  supply, or reconfigure the plugin to supply more (a larger per-node block, prefix
  delegation, an additional pool). Lowering `maxPods` costs density; leaving the mismatch
  costs one outage per node, indefinitely.
- Cluster-wide exhaustion needs address space, not tuning. Add a pool or a subnet if the
  plugin supports it. Do not assume the cluster pod CIDR can be resized after the fact —
  usually it cannot, and that is a migration rather than a change.
- **Do not add nodes to fix a subnet-wide shortage.** More nodes consume more addresses and
  make it worse.

# Not covered

- **Pods stuck `Pending` with `FailedScheduling`** — no node assigned at all. See the
  unschedulable playbook, and the autoscaler playbook when no node ever appears.
- **`ContainerCreating` caused by storage**, which shows `FailedMount` or
  `FailedAttachVolume` rather than `FailedCreatePodSandBox`. Same pod state, unrelated cause;
  the storage playbooks cover it.
- **Other `FailedCreatePodSandBox` causes** — a missing or crashed CNI plugin, a container
  runtime failure, a mutating webhook injecting a sidecar that cannot start.
- **Traffic dropped after the pod has an address.** That is policy or routing — see the
  NetworkPolicy and DNS playbooks.
- **CNI selection, IPAM mode design, and cluster network sizing.**
- **Cloud VPC and subnet design**, beyond recognising that the subnet is the constraint.
- **Node-level pod-density tuning for performance**, as opposed to for addressability.
