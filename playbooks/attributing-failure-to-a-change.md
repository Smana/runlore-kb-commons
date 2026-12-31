---
type: Playbook
title: Attributing a broken workload to the change that caused it, or to no change at all
description: A workload broke and the question is which change did it, or whether one did. Alerts name the symptom, never the cause, so this rebuilds the timeline from ReplicaSet history, Helm and GitOps revisions actually applied, re-pushed image tags, in-place ConfigMap edits and cloud API changes, then hands off to the symptom playbook.
tags: [triage, what-changed, change-correlation, rollback, rollout, replicaset, revision, helm, gitops, flux, argocd, lastAppliedRevision, observedGeneration, image-digest, imageID, mutable-tag, configmap, checksum, timeline, cloudtrail, KubeDeploymentRolloutStuck, KubePodCrashLooping, KubePodNotReady]
timestamp: "2026-08-03"
status: active
last_validated: "2026-12-31"
---

# Symptom

An alert names what is broken and never why. One question decides most incidents before the
symptom is worth deep diagnosis: **did something change, and which change.** Rolling back an
unrelated change leaves the real cause (a limit crossed, a credential expired, a dependency
down) running; concluding "nothing changed" without checking where changes hide sends you
debugging application code over a config edit.

This entry decides what to blame, then hands off to the symptom's own playbook.

# Investigate

1. **Fix the start time first.** Alerts fire after their `for` duration. Take the earliest of
   the alert's `startsAt` minus its `for`, the first Warning event, and the terminated
   container's finish time. `incident_timeline` merges these; `kube_events` and `pod_status`
   give the raw events and `Last State: Terminated`. Search a window around that time.
2. **Did the workload's own spec change?** `what_changed` (namespace, name = the workload or
   its GitOps owner) lists rollouts and revisions in the window. A ReplicaSet created in the
   window is the change; by hand, `kubectl -n <ns> rollout history deployment/<name>`.
3. **Has it rolled out at all?** `resource_spec`: `.metadata.generation` unequal to
   `.status.observedGeneration` means the running pods predate the change, and the question
   becomes why the rollout is stuck.
4. **Read the revision the GitOps controller applied, not the branch head.**
   `gitops_resource_status` and `workload_ownership` give the owner and its revision: a Flux
   Kustomization's `.status.lastAppliedRevision`, a HelmRelease's first `.status.history` entry
   (newest first) and `.status.lastAttemptedRevision`, an Argo CD Application's
   `.status.sync.revision` and `.status.history`. A stalled reconciler runs an older commit
   than Git shows. `source_diff` reads what changed between two versions.
5. **Hunt the changes that leave no rollout behind:**
   - **A re-pushed mutable tag**: same `image`, different `.status.containerStatuses[].imageID`
     across pods or ReplicaSets (`pod_status`).
   - **A ConfigMap or Secret edited in place** with no checksum annotation on the pod template:
     only pods that restart afterwards see the new content, so one replica breaks at 3am.
   - **Cluster-scoped changes**: an admission webhook or policy, a CRD upgrade, RBAC, a
     namespace label a policy selects on.
   - **The platform underneath**: node image roll, CNI or CSI upgrade, control-plane version.
   - **The cloud account**: `cloud_what_changed` lists mutating API calls on a named resource
     (IAM role, security group, load balancer, DNS record), allowing for about 15 minutes of
     audit-log lag; `failed_only=true` shows rejected calls.
6. **Watch for the latent change.** A bad value can land hours before it bites, because
   nothing read it until a pod restarted. A change outside the window plus a restart inside it:
   the restart is the trigger, the change is the cause.
7. **If nothing changed, say so and pivot** to growth against a fixed limit (memory, disk, IP
   addresses, quota), an expiry (certificate, token) or an upstream failure.

# Common causes

The ways attribution goes wrong:

- **Blaming the newest commit** because it is newest, not because it falls in the window.
- **Missing an in-place ConfigMap or Secret edit**, or a **re-pushed tag**, because no rollout
  shows it.
- **Comparing against Git HEAD** instead of the applied revision.
- **Stopping at the first change** in a window that holds several.
- **Blaming a change when a limit was reached.** The rollback restart clears the symptom, so
  it looks like it worked, and the problem returns on its own schedule.

# Resolution

- **Once attributed, revert that change, then diagnose.** First settle whether it already
  migrated a schema or rewrote stored data: rolling such a change back can cost more than the
  outage.
- **Revert where the controller reads from.** Under GitOps, `kubectl rollout undo` and
  `helm rollback` are undone at the next reconcile; use them to buy minutes and say that you
  did.
- **Revert the smallest thing that covers the window.** Reverting a batch erases the evidence
  of which change it was.
- **Cannot attribute it but have a known-good revision?** Rolling back is still a cheap test:
  if the symptom survives, no change caused it.
- **If nothing changed, roll nothing back.**

# Not covered

- **The symptoms themselves**: each has its own playbook.
- **Whether a rollback is safe** for a workload that has migrated data.
- **Who made the change and whether it was authorised**: audit and change management.
- **Bisecting inside a release** to the application commit at fault.
- **Retention limits**: `revisionHistoryLimit` garbage-collects old ReplicaSets and Helm
  truncates history, so an old enough change may only survive in Git.
