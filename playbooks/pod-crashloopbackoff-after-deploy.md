---
type: Playbook
title: Pod in CrashLoopBackOff shortly after a deploy, container exiting on start
description: KubePodCrashLooping fires because a container exits repeatedly (exit code 1, 2, 139, 143 or 0) right after a new image, config or args landed; the kubelet backs off restarts and the Deployment never completes its rollout. The previous container's logs and the exit code carry the diagnosis.
tags: [pod, container, crashloopbackoff, CrashLoopBackOff, restart, back-off, deploy, rollout, exit-code, exit-1, exit-143, liveness, previous-logs, KubePodCrashLooping, KubeDeploymentReplicasMismatch, KubeDeploymentRolloutStuck]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

`KubePodCrashLooping` fires and the pod shows `CrashLoopBackOff` with a climbing restart count
and events like `Back-off restarting failed container`. `KubeDeploymentReplicasMismatch` or
`KubeDeploymentRolloutStuck` follows because the new ReplicaSet never reaches its count. A
change (image tag, ConfigMap, Secret, command or args) usually landed minutes before. Old
pods keep serving while the rollout is stuck.

# Investigate

1. **Read the previous container's logs.** `pod_logs` with `previous=true`; by hand,
   `kubectl -n <ns> logs <pod> --previous`. The running container is in backoff and the crash
   is in the terminated instance; forgetting this flag stalls more investigations than any
   other step.
2. **Read the exit code.** `pod_status` shows `Last State: Terminated` per container:
   - `1`, `2`: application error; the logs have it.
   - `137`: SIGKILL. Check `Reason: OOMKilled` first (the OOMKilled playbook).
   - `139`: SIGSEGV, a native crash.
   - `143`: SIGTERM; something asked it to stop, usually a failing liveness probe
     (`Liveness probe failed` events).
   - `0` with restarts: the process exits cleanly, which still crash-loops a long-running
     container; usually wrong `command` or `args`, or a one-shot process in a Deployment.
3. **Name the change.** `what_changed` on the workload or its GitOps owner gives the rollout
   and revision; `source_diff` reads the code or config diff behind an image bump.
   `workload_ownership` confirms which GitOps object to revert.
4. **Check events for what logs never show.** `kube_events` (object = the pod): mount
   failures, probe failures, admission changes.
5. **Check the dependency it needs at start.** If logs show a refused or timed-out connection,
   `network_drops` and the upstream-dependency playbook.

# Common causes

- **A startup error in the new image**: failed migration, missing dependency, failed
  self-check.
- **A required environment variable missing or renamed**, so the process reads it and exits. A
  missing ConfigMap or Secret **key** does not crash-loop: the container is never created and
  waits in `CreateContainerConfigError` (its own playbook).
- **Wrong `command` or `args`** after a base image change (entrypoint moved, no shell in a
  distroless image).
- **A dependency unreachable at startup** and an app that exits rather than retrying.
- **A memory limit below startup usage**: check `OOMKilled`.
- **A file permission problem** after `runAsNonRoot`, `runAsUser` or `fsGroup` changed.
- **A liveness probe too aggressive** for a slower new startup (exit 143); a `startupProbe`
  fixes that.

# Resolution

- **Roll back first** when a deploy caused it: revert the image or config commit in Git and let
  the controller reconcile. `kubectl rollout undo` is faster but undone by the next reconcile;
  use it only to buy time.
- **Then fix forward** from the exit code and the previous logs: restore the variable, correct
  the entrypoint, raise the limit, add a `startupProbe`, fix the bug.
- **Exit code `0`:** check whether the workload belongs in a Job or CronJob.

# Not covered

- **OOMKilled** (exit 137, `Reason: OOMKilled`): the OOMKilled playbook.
- **Running but never Ready** with zero restarts: the readiness probe playbook.
- **`ImagePullBackOff`** and **`CreateContainerConfigError`**: the container never started.
- **`Init:CrashLoopBackOff`**: the init-container playbook.
- **Crash loops with no deploy**: the attribution playbook decides what changed.
- Application debugging beyond naming the change that introduced the crash.
