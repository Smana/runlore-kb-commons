---
type: Playbook
title: Deployment rollout stuck with Progressing=False reason ProgressDeadlineExceeded
description: A Deployment rollout stops making progress, so after progressDeadlineSeconds (600s by default) it reports Progressing=False with reason ProgressDeadlineExceeded and KubeDeploymentRolloutStuck fires; new pods never become available, or the ReplicaSet cannot create them at all (ReplicaFailure FailedCreate from a quota or admission denial).
tags: [deployment, rollout, replicaset, ProgressDeadlineExceeded, progressDeadlineSeconds, Progressing, ReplicaFailure, FailedCreate, exceeded-quota, PodSecurity, maxUnavailable, maxSurge, paused, KubeDeploymentRolloutStuck, KubeDeploymentReplicasMismatch, KubeDeploymentGenerationMismatch]
timestamp: "2026-12-31"
status: active
last_validated: "2026-12-31"
---

# Symptom

`KubeDeploymentRolloutStuck` (kubernetes-mixin, over
`kube_deployment_status_condition{condition="Progressing",status="false"}`) fires and the
Deployment's `Progressing` condition reads `False` with reason `ProgressDeadlineExceeded`
(`ReplicaSet "<name>" has timed out progressing`). `kubectl rollout status` exits non-zero. The
controller takes **no action on its own**: the old ReplicaSet keeps serving within
`maxUnavailable`, and the new one stays where it stopped. Argo CD reports the Application
`Degraded` from this condition.

Two different failures share this condition:

- **Pods are created and never become available**: crash loop, failing readiness, image pull,
  unschedulable.
- **Pods are never created**: the Deployment also shows `ReplicaFailure=True` reason
  `FailedCreate`, and the new ReplicaSet's events carry the API error, for example
  `exceeded quota` or `violates PodSecurity`.

# Investigate

1. **Read the conditions.** `resource_spec` on the Deployment shows `replicas`, the conditions
   and `.spec.paused` first. `ReplicaFailure` present means pods are not being created;
   `Progressing` reason `DeploymentPaused` means someone paused it.
2. **Read the new ReplicaSet's events.** `kube_events` (object = the newest ReplicaSet):
   `FailedCreate` carries the admission or quota error verbatim.
3. **If pods exist, read them.** `pod_status` on the new ReplicaSet's pods: waiting reason,
   restarts, readiness. Each state has its own playbook (crash loop, readiness probe, image pull,
   unschedulable, config error).
4. **Name the change.** `what_changed` (name = the Deployment or its GitOps owner) and
   `source_diff`: the image, config or resource change that started the rollout.
5. **Check the namespace limits** for `FailedCreate`. `resource_spec` on the ResourceQuota
   (`used` against `hard`) and the LimitRange.
6. **Check the rollout arithmetic.** With `maxSurge: 0` and `maxUnavailable: 0` nothing can move;
   with a quota at its limit, `maxSurge` pods cannot be created.

# Common causes

- **New pods crash, fail readiness or never pull**: the most common case; follow the pod state.
- **A ResourceQuota at its limit**, so surge pods are refused (`exceeded quota`). Rollouts need
  headroom for `maxSurge` pods above the steady state.
- **An admission rejection** of the pod template: Pod Security Admission
  (`violates PodSecurity "restricted:latest"`), a policy engine, a webhook that times out.
- **Pods Pending for lack of capacity** while the autoscaler cannot add nodes.
- **A paused Deployment** (`kubectl rollout pause`) left paused.
- **`progressDeadlineSeconds` shorter than a legitimately slow start.**

# Resolution

- **Revert the change in Git** when the new pods are broken; the controller rolls back to the
  previous template and the old ReplicaSet scales up. `kubectl rollout undo` is a stopgap under
  GitOps.
- **For `FailedCreate` on quota**, raise the quota or lower requests in Git; for an admission
  denial, fix the pod template to satisfy the policy rather than exempting the namespace.
- **For a paused Deployment**, find who paused it, then `kubectl rollout resume`.
- **Raise `progressDeadlineSeconds`** only when a slow start is legitimate and measured.

# Not covered

- **Diagnosing the new pods**: the crash-loop, readiness, image-pull, unschedulable and
  config-error playbooks.
- **StatefulSet rollouts** (`KubeStatefulSetUpdateNotRolledOut`): with `OrderedReady`, a broken
  pod blocks the rollout and, after reverting the template, may need deleting by hand before
  the controller recreates it.
- **DaemonSet rollouts** (`KubeDaemonSetRolloutStuck`).
- **Admission webhooks timing out**: the admission webhook playbook.
- Progressive delivery controllers (Argo Rollouts, Flagger) and their own abort states.
