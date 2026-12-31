---
type: Playbook
title: Attributing a broken workload to the change that caused it
description: A workload broke and the question is which change did it - or whether a change did it at all. Alerts name the symptom and never the cause, so this reconstructs the timeline across ReplicaSet history, Helm revisions, the revision a GitOps controller actually applied, and the in-place edits that leave no rollout behind.
tags: [triage, what-changed, change-correlation, rollback, rollout, replicaset, revision, helm, gitops, flux, argocd, lastAppliedRevision, observedGeneration, image-digest, imageID, mutable-tag, configmap, checksum, timeline, KubeDeploymentRolloutStuck, KubePodCrashLooping, KubePodNotReady]
timestamp: "2026-08-03"
status: active
last_validated: "2026-08-03"
---

# Symptom

An alert names what is broken and never names why. Before the symptom is worth diagnosing in
depth, one question decides most incidents: **did something change, and if so which change.**

Getting it wrong is expensive in both directions. Roll back an unrelated change and the real
cause — a threshold crossed, a credential expired, a dependency down — keeps running while
the timeline records a fix that was not one. Conclude "nothing changed" without checking the
places changes hide, and you diagnose an application bug that is really a config edit.

This entry does not diagnose any symptom. It decides what to blame, and then hands off.

# Investigate

1. **Fix the start time before looking for changes.** Not "when the alert fired" — alerts have
   a `for` duration and fire minutes late. Take the earliest of: the alert's `startsAt` minus
   its `for`; the first Warning event
   (`kubectl -n <ns> get events --sort-by=.lastTimestamp`); and the terminated container's
   finish time from `kubectl -n <ns> describe pod <pod>` (`Last State: Terminated`). Search a
   window around **that**, not around now. Every step below is only as good as this one.
2. **Did the workload's own spec change?**
   `kubectl -n <ns> get rs -l <selector> --sort-by=.metadata.creationTimestamp` — a ReplicaSet
   created inside the window *is* the change, and its diff against the previous one is the
   content of the change. `kubectl -n <ns> rollout history deployment/<name>` gives the same
   thing with revision numbers.
3. **Is the controller applying what you think it is?** Compare `.metadata.generation` with
   `.status.observedGeneration`. Unequal means the change has not rolled out at all and the
   running pods predate it — which changes the question from "what broke it" to "why is the
   rollout stuck".
4. For Helm, `helm -n <ns> history <release>` lists revisions with timestamps. Under GitOps
   the release is owned by a controller, so cross-check what the controller believes it
   applied rather than trusting the revision alone.
5. **Read the revision the GitOps controller actually applied, not the branch head.** Flux
   exposes `.status.lastAppliedRevision` on Kustomizations; on HelmReleases that field is
   gone from the v2 API — read the first entry of `.status.history` (newest first) and, for a failed
   attempt, `.status.lastAttemptedRevision`. Argo CD exposes `.status.sync.revision`, with
   the operation's start and finish times under `.status.operationState` and previously
   deployed revisions in `.status.history`. When a reconciler is stalled the cluster runs an
   older commit than Git shows — and that gap is sometimes the incident itself rather than a
   detail of it.
6. **Hunt the changes that leave no rollout behind**, because step 2 cannot see them:
   - **A mutable tag re-pushed.** The pod spec is byte-identical and the running image is not.
     Compare `.status.containerStatuses[].imageID` — a digest — across pods and across
     ReplicaSets. Same `image`, different `imageID`, is the entire story.
   - **A ConfigMap or Secret edited in place**, with no checksum annotation on the pod
     template. No rollout occurs; the new content reaches only the pods that restart
     afterwards. This is why "it broke on one replica at 3am" is a real and common shape.
   - **Cluster-scoped changes** — an admission policy, a webhook, a CRD upgrade, an RBAC
     change, a namespace label that a policy or NetworkPolicy selects on.
   - **The platform underneath** — a node image or kernel roll, a CNI or CSI upgrade, a
     control-plane version bump. Nothing in your namespace changed and your workload broke.
7. **Watch for the latent change.** A bad value can land hours before it bites, because
   nothing read it until a pod restarted. When the timeline shows a change well outside your
   window and a restart inside it, the restart is the trigger and the change is still the
   cause. Widen the search rather than concluding nothing changed.
8. **If nothing changed, say so and pivot.** A workload that breaks with no change crossed a
   threshold: growth against a fixed limit (memory, disk, addresses, quota), an expiry
   (certificate, token, credential), or an upstream failure. Those are the causes people skip
   because "it must have been a deploy".

# Common causes

These are the ways the attribution goes wrong, which matter more than the ways it goes right.

- Blaming the most recent commit because it is the most recent. Recency is not correlation —
  check it against the window from step 1.
- Missing an in-place ConfigMap or Secret edit, because there was no rollout to find.
- Missing a re-pushed mutable tag, because the spec is identical and looks innocent.
- Comparing against Git's HEAD instead of the revision the controller actually applied.
- Treating a restart as the change when the restart only exposed an older one.
- Stopping at the first change found, in a window that contains several.
- Concluding a change caused it when nothing changed and a limit was simply reached. This is
  the most expensive error of the set, because the rollback appears to work — the restart
  clears the symptom — and the problem returns on its own schedule.

# Resolution

- Once attributed, **revert that change first and diagnose afterwards.** Reverting is
  reversible; a forward fix written under pressure is not — with one exception to settle
  before you move. A change that has already migrated data or altered a schema is frequently
  not reversible at all, and rolling it back can cost more than the outage did. Establish
  that for anything stateful first; the rest of this list assumes you have.
- Revert where the controller reads from. Under GitOps, `kubectl rollout undo` and
  `helm rollback` are erased at the next reconcile — use them only to buy minutes, and say
  out loud that you did, so the next responder is not surprised when it comes back.
- **Revert the smallest thing that covers the window.** Reverting a batch to be safe destroys
  the evidence of which change it was, and you will need that evidence tomorrow.
- If you cannot attribute it and there is a known-good previous revision, rolling back to it
  is still right — it is a test as much as a fix. If the symptom survives the rollback, you
  have learned cheaply that no change caused it.
- If nothing changed, roll nothing back. Go to the threshold: what grew, what expired, what
  upstream failed.

# Not covered

- **Every symptom itself.** Crash loops, image pulls, probes, OOM, storage, policy, DNS,
  scheduling — this entry only decides what to blame; each of those explains what to do next.
- **Whether a rollback is safe.** Schema migrations and data-format changes are frequently
  not reversible, and "roll back first" does not extend to a workload that has already
  migrated its data. Establish that before reverting anything stateful.
- **Who made the change and whether it was authorised** — audit logs and change management,
  outside the cluster's own state.
- **Bisecting inside a release** to find which application commit is at fault.
- **Cloud-provider change history**, which is frequently decisive and lives entirely outside
  Kubernetes. Know that it is a source; querying it is out of scope here.
- **Drift correction semantics** — what a controller re-applies, what pruning deletes, and
  when. That a controller reverting a manual change is itself a change is in scope here; the
  mechanics are not.
- **Retention limits.** Old ReplicaSets are garbage-collected by
  `revisionHistoryLimit` and Helm history is truncated, so an old-enough change may leave no
  trace in the cluster at all — Git is then the only record.
