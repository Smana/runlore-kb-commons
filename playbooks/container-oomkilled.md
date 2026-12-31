---
type: Playbook
title: Container OOMKilled with exit code 137, working set at its memory limit
description: A container is killed by the kernel OOM killer with reason OOMKilled and exit code 137 because its working set reached its memory limit (or the node ran out of memory); KubeContainerOOMKilled or KubePodCrashLooping fires and the pod restarts.
tags: [container, memory, oom, oomkilled, OOMKilled, limits, requests, exit-137, working-set, SystemOOM, heap, KubeContainerOOMKilled, KubePodCrashLooping, KubeDeploymentReplicasMismatch, container_memory_working_set_bytes]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

A container restarts with `Last State: Terminated`, `Reason: OOMKilled`, `Exit Code: 137`. It
surfaces as `KubePodCrashLooping` (kubernetes-mixin) plus a local OOM rule:
`KubeContainerOOMKilled` is the common name, over
`kube_pod_container_status_last_terminated_reason{reason="OOMKilled"}`, and is **not** in the
upstream mixin.

Two shapes need different fixes: **OOM at startup** (the limit is below what the process needs
to boot) and **OOM after minutes or hours** (a leak, an unbounded cache, or memory that scales
with traffic).

# Investigate

1. **Confirm the reason and the container.** `pod_status` shows the last terminated state per
   container. A sidecar can be the one killed.
2. **Compare usage to the limit over time.** `query_metrics_range` on
   `container_memory_working_set_bytes{namespace="<ns>",pod=~"<pod>.*",container!=""}` against
   `kube_pod_container_resource_limits{resource="memory",namespace="<ns>",pod=~"<pod>.*"}`.
   Working set (usage minus inactive file cache) is the closest series to what the OOM killer
   acts on; RSS under-reads and total usage over-reads.
3. **Read the curve before the kill.** A sawtooth that resets on each restart is a leak; a step
   change is a workload or config change.
4. **Was it the container's limit or the node?** If the working set was well below the limit,
   look for a `SystemOOM` event on the node (`kube_events`, object = the node): the node ran out
   of memory and the kernel picked a victim by OOM score, BestEffort and Burstable pods first.
   That is the node memory pressure playbook.
5. **Read the resources.** `resource_spec` on the workload: is a limit set, and how far is it
   from the request?
6. **Name the change.** `what_changed` and `source_diff`: an image bump, a feature flag, a
   runtime version, a heap setting, or a values change that lowered the limit.

# Common causes

- **The limit is below the real working set**: a guess that was never revised.
- **A runtime that sizes its heap from host memory** instead of the cgroup limit. Current JVMs
  and .NET read cgroups; older runtimes and some custom allocators do not.
- **An unbounded in-process cache or connection pool** growing with traffic.
- **A leak introduced by the last image.**
- **A batch or report path** that spikes far above steady state.
- **A values change lowered the limit** and nobody tied it to this workload.

# Resolution

- **Short term:** raise the limit above the observed peak working set, in Git, and reconcile.
  Raise the **request** with it; a request far below the limit lands the pod on nodes that
  cannot honour the limit and turns its growth into node memory pressure.
- **Then decide whether the limit was wrong or the code is.** A leak fixed by a bigger limit
  comes back with a longer fuse; say which you concluded and why.
- **For runtimes with their own heap setting**, size the heap below the limit and leave
  headroom for non-heap memory; a raised limit does nothing if the runtime never grows into it.
- **If the last image caused it**, revert the image.

# Not covered

- **Node memory pressure and eviction** (`Reason: Evicted`, `SystemOOM`): the node memory
  pressure playbook.
- **Exit code 137 without `OOMKilled`**: a plain SIGKILL, often a failed liveness probe; see
  the crash-loop playbook.
- **Choosing a limit value**, which depends on the workload's peak.
- **Profiling the application** to find the leak, and runtime tuning beyond cgroup awareness.
- Fleet-wide overcommit policy.
