---
type: Playbook
title: Pod blocked in Init:Error, Init:CrashLoopBackOff or Init:0/N because an init container fails or never exits
description: A pod sits in Init:N/M, Init:Error or Init:CrashLoopBackOff because an init container never exits 0 (dependency wait loop, failing migration, config fetch denied), so the main containers never start, the rollout stalls and KubePodNotReady fires.
tags: [pod, initcontainer, init, Init-Error, Init-CrashLoopBackOff, Init-CreateContainerConfigError, PodInitialized, migration, wait-for, sidecar, KubePodNotReady, KubeContainerWaiting, KubeDeploymentReplicasMismatch, KubeStatefulSetReplicasMismatch, KubeDeploymentRolloutStuck]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

The pod status reads `Init:0/2`, `Init:Error` or `Init:CrashLoopBackOff`, and `KubePodNotReady`
fires. Init containers run **one after another, each to completion, before any app container
starts**, so one failing init container blocks the pod indefinitely and the main container
has no logs. In `Init:N/M`, the stuck container is index `N` (zero-based) of
`.spec.initContainers`.

# Investigate

1. **See which init container is stuck and how.** `pod_status` shows each init container's
   state, exit code, reason and restart count; `kube_events` (object = the pod) covers mount and
   image failures that leave no logs.
2. **Read its logs.** `pod_logs` reads the init containers first while the pod's
   `PodInitialized` condition is False, and `previous=true` gives the last failed run. By hand
   you must pass `-c <init-container>` (and `--previous`); without `-c`, `kubectl logs`
   targets an app container that never started.
3. **Running, not failing?** `Init:0/N` for minutes with no restarts means it is waiting on
   something: a dependency check loop, a lock, a volume. Its logs say what it polls.
   `network_drops` shows whether a NetworkPolicy denies that connection.
4. **Rule out config and image.** `Init:CreateContainerConfigError` is a missing ConfigMap or
   Secret key; `Init:ImagePullBackOff` is a registry problem. Both have their own playbooks.
5. **Name the change.** `what_changed` on the workload: a new init container, a migration in a
   new image, or a security context change.

# Common causes

- **A wait-for-dependency loop** polling a service that is down, unreachable or denied by a
  NetworkPolicy. It loops forever by design.
- **A schema migration** that fails or waits on a lock another pod holds. With several
  replicas rolling at once, migrations can block each other.
- **A config or secret fetch** (secrets manager agent, config service) failing on auth,
  often because the ServiceAccount lost its binding.
- **A permission error on a shared `emptyDir`** after `runAsUser` or `fsGroup` changed: the
  init container writes as one UID, the app reads as another.
- **A missing ConfigMap or Secret**: `Init:CreateContainerConfigError` for an env reference,
  `FailedMount` before init for a volume.
- **A wrong or unpushed init image tag.**

# Resolution

- **Fix what it waits on.** A dependency-check init container is reporting a real outage;
  resolve that and the pod proceeds with no change to this workload.
- **For a stuck migration**, clear the lock or let the in-flight migration finish. If replicas
  block each other, run the migration once, as a Job or a Helm hook, rather than per pod.
- **For auth or config fetch failures**, restore the credential or binding.
- **Do not remove the init container to unblock the rollout.** It guarantees a precondition;
  removing it starts the app against a broken one.
- **If the change that added it is wrong**, revert it in Git.

# Not covered

- **Native sidecars** (init containers with `restartPolicy: Always`) keep running rather than
  completing; one whose `startupProbe` never succeeds also blocks the init containers after it.
- **Main-container crash loops** after init completed: the crash-loop playbook.
- **`Init:ImagePullBackOff`**: the image-pull playbook.
- **Pods `Pending`**, which never started init: the unschedulable playbook.
- **Why the polled dependency is down**: the upstream-dependency playbook.
- Writing the migration, or a migration strategy for multi-replica rollouts.
