---
type: Playbook
title: Pod Running but never Ready (0/1, zero restarts) because its readiness probe fails
description: KubePodNotReady and KubeDeploymentReplicasMismatch fire while the pod stays Running with READY 0/1 and zero restarts, because its readiness probe never succeeds (Readiness probe failed connection refused, timeout, HTTP 503), so the EndpointSlice marks it not ready and the rollout stalls.
tags: [pod, readiness, probe, readinessProbe, startupProbe, livenessProbe, Readiness-probe-failed, Unhealthy, endpoints, endpointslice, rollout, timeoutSeconds, KubePodNotReady, KubeDeploymentReplicasMismatch, KubeStatefulSetReplicasMismatch, KubeDeploymentRolloutStuck]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

`KubePodNotReady` fires and the pod shows `Running`, `READY 0/1` and, the key signal,
**`RESTARTS 0`**. The process is alive as far as the kubelet knows; it never reports ready, so
the EndpointSlice marks it `ready: false`, the Service stops sending it traffic, and the
rollout stalls with `KubeDeploymentReplicasMismatch`. Pod events show `Unhealthy` with
`Readiness probe failed: <reason>`.

Zero restarts separates this from a crash loop. Climbing restarts mean a liveness probe is
failing too.

# Investigate

1. **Read the probe failure.** `kube_events` (object = the pod): the `Unhealthy` message is the
   diagnosis: `connection refused`, `context deadline exceeded` (timeout), an HTTP status such
   as 503, or an exec probe's exit code.
2. **Read the probe definition.** `resource_spec` on the pod or workload: path, port, scheme,
   `initialDelaySeconds`, `periodSeconds`, `timeoutSeconds` (default 1s), `failureThreshold`,
   and whether a `startupProbe` exists.
3. **Read the application's own account.** `pod_logs`: apps usually log why they are not ready
   (waiting on a migration, a leader election, a dependency).
4. **Name the change.** `what_changed` and `source_diff` on the workload: probe regressions are
   often a copied port number or a renamed container port.
5. **If the endpoint depends on another service**, check it: `network_drops` from the pod's
   namespace and the upstream-dependency playbook.
6. **By hand, test from inside:** `kubectl -n <ns> exec <pod> -- wget -qO- localhost:<port><path>`.
   Answering inside while the probe fails means a port, scheme or bind-address mismatch, not the
   application.

# Common causes

- **Startup slower than `initialDelaySeconds`**, so the probe fails before the app is up; with
  a liveness probe and no `startupProbe`, the pod is killed mid-boot and never recovers.
- **Wrong port, path or scheme** (`HTTP` against an HTTPS-only listener, a renamed port).
- **The endpoint honestly reports not ready**: a dependency is unreachable or a leader election
  has not resolved.
- **`timeoutSeconds: 1` against a handler that does real work**: under load it times out and
  takes healthy pods out of rotation when they are most needed.
- **The app binds `127.0.0.1`** instead of `0.0.0.0`, so the kubelet cannot reach it.
- **A mesh sidecar** that starts after the app or rewrites the probe. A NetworkPolicy cannot
  cause this: traffic from the pod's own node, where the kubelet probes from, is always allowed.

# Resolution

- **Fix the mismatch the event named** (port, path, scheme, timeout) in Git.
- **For slow starts, add a `startupProbe`** rather than inflating `initialDelaySeconds`; it holds
  off liveness and readiness until the app is up.
- **If readiness honestly reports a broken dependency, do not relax the probe.** Loosening it
  puts a non-functional pod into rotation and turns a visible outage into silent errors. Fix the
  dependency.
- **Raise `timeoutSeconds`** when the handler does real work, and make the handler cheap.
- **If a deploy introduced it**, revert in Git.

# Not covered

- **Crash loops** (restarts climbing): the crash-loop playbook.
- **Liveness kill loops**: mitigated with a `startupProbe` or a longer `failureThreshold`.
- **Pods `Pending`** (no probe has run) and **`Init:` states** (main container not started).
- **Why the dependency is down**: when many unrelated workloads fail readiness against the same
  host, the upstream-dependency playbook.
- Service mesh probe rewriting specifics.
