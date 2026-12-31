---
type: Playbook
title: Argo CD Application stuck OutOfSync or flapping Synced and OutOfSync
description: An Argo CD Application stays OutOfSync sync after sync, or flaps between Synced and OutOfSync under selfHeal, because another writer (mutating webhook, HPA, operator, second GitOps controller) keeps changing a field Argo manages; alerts such as ArgoCDAppOutOfSync fire.
tags: [argocd, argo-cd, application, gitops, outofsync, drift, selfheal, ArgoCDAppOutOfSync, ArgoAppNotSynced, ArgoCdAppOutOfSync, ArgoCDAppSyncFailed, ComparisonError, ignoreDifferences, managedFields, RespectIgnoreDifferences, argocd_app_info]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

An Argo CD `Application` reports `OutOfSync` and stays there, or oscillates
`Synced → OutOfSync → Synced` on a short cycle with `selfHeal: true`. Syncs report success; the
diff comes straight back. Alert names vary because Argo CD ships no rules:
`ArgoCDAppOutOfSync`, `ArgoAppNotSynced`, `ArgoCdAppOutOfSync`, usually over
`argocd_app_info{sync_status="OutOfSync"}`.

The flapping variant is the important tell: two parties write the same field, a **write
loop** rather than one-off drift.

# Investigate

1. **Read the diff.** `workload_ownership` on the drifting object shows its GitOps owner and
   the live drift; by hand, `argocd app diff <app>`. Ask "who else writes this field?" first.
2. **Name the other writer.** `kubectl -n <ns> get <kind>/<name> -o yaml --show-managed-fields`:
   `managedFields` names it by field manager (an operator, a mutating webhook, the HPA
   controller, a mesh injector). `resource_spec` shows the current spec.
3. **Rule out a generation failure.** `gitops_resource_status` (kind `Application`): a
   `ComparisonError` condition means Argo could not render the desired manifests, and the sync
   status reads `Unknown`, not OutOfSync.
4. **Spot a self-heal loop.** `what_changed` (name = the Application) or
   `argocd app history <app>`: a growing history with no Git commits behind it means
   self-heal is re-syncing the same revision.
5. **Read the sync policy.** `resource_spec` on the Application: `spec.syncPolicy.automated`
   (`selfHeal`, `prune`), `spec.ignoreDifferences`, and `syncOptions`.
6. **For Helm-sourced apps**, render the same values with `helm template` twice. A chart that
   injects a timestamp, random value or checksum annotation never syncs stably.

# Common causes

- **A mutating admission webhook** (sidecar injector, policy engine defaulting labels, image
  mutator) rewrites the object right after Argo applies it.
- **An HPA manages `spec.replicas`** while Git also declares it; every scale event is drift.
- **A defaulted field** Argo's diff does not normalise for that kind.
- **A chart that renders non-deterministically**: `randAlphaNum`, `now`, a checksum over a
  value that changes.
- **Two GitOps controllers own the object** (a Flux Kustomization and an Argo Application
  applying the same manifests).
- **`ComparisonError`** from an unreachable Git or Helm source, a missing values file or a
  failing plugin: status `Unknown`, not OutOfSync.

# Resolution

- **Identify the other writer first.** An `ignoreDifferences` rule written without knowing who
  writes the field hides a real problem.
- **Then pick the honest owner:**
  - HPA-managed replicas: remove `replicas` from Git.
  - Injected or defaulted fields: an `ignoreDifferences` entry with a precise `jsonPointers` or
    `jqPathExpressions` path, or `managedFieldsManagers` naming the other writer. Never ignore a
    whole resource. Add the sync option `RespectIgnoreDifferences=true` so a sync does not
    overwrite the ignored field either.
  - Two controllers: remove one owner. Dual ownership has no stable resolution.
  - Non-deterministic chart output: pin the value, or ignore that one annotation path.
- **Disable `selfHeal` only while investigating**, and turn it back on: a permanently disabled
  self-heal quietly ends GitOps enforcement for that app.

# Not covered

- **Degraded health** while Synced: the Application-degraded playbook.
- **Syncs that fail outright** with an apply error rather than reverting.
- **Flux drift correction**, a different mechanism.
- **ApplicationSet** generators adding or removing Applications.
- **Choosing which controller should own a resource** in a mixed Flux and Argo estate: an
  architecture decision this entry can only flag.
- Argo CD's own components (repo-server, application-controller).
