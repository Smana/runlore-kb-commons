---
type: Playbook
title: Flux Kustomization Ready=False with BuildFailed, ReconciliationFailed or HealthCheckFailed
description: A Flux Kustomization reports Ready=False with reason BuildFailed, ReconciliationFailed, HealthCheckFailed, PruneFailed, ArtifactFailed or DependencyNotReady, FluxReconciliationFailure (a local alert name) fires, and nothing from that path reaches the cluster, so a recent change "never showed up".
tags: [flux, kustomization, kustomize, kustomize-controller, gitops, FluxReconciliationFailure, BuildFailed, ReconciliationFailed, HealthCheckFailed, PruneFailed, ArtifactFailed, DependencyNotReady, ProgressingWithRetry, patch, immutable]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

A `Kustomization` shows `READY=False` (`flux get kustomizations -A`) with a reason such as
`BuildFailed`, `ReconciliationFailed`, `HealthCheckFailed`, `PruneFailed`, `ArtifactFailed` or
`DependencyNotReady`, often with `Reconciling=True` reason `ProgressingWithRetry`. The
reconciler applies the whole path as one unit, so **one broken file freezes every resource in
it**; the visible effect is usually "my change never showed up". `.status.lastAppliedRevision`
lags `.status.lastAttemptedRevision`.

Flux ships no alerting rules; `FluxReconciliationFailure` is a common local alert name over
`gotk_resource_info{ready="False"}` or notification-controller events.

# Investigate

1. **Read the condition.** `gitops_resource_status` (kind `Kustomization`); by hand,
   `kubectl -n <ns> get kustomization <name> -o yaml`. The message names the file and line for
   build errors and the object for apply errors.
2. **Route by reason.**
   - `ArtifactFailed`: the source failed, not the build. `gitops_tree` shows the
     `GitRepository` or `OCIRepository`; read its condition (auth, ref, reachability).
   - `DependencyNotReady`: a `dependsOn` Kustomization is not Ready; investigate that one.
   - `HealthCheckFailed`: the manifests applied but a health-check target, or with
     `.spec.wait: true` any applied object, never became Ready. Diagnose that workload with
     `pod_status` and `kube_events`.
   - `BuildFailed`, `ReconciliationFailed`, `PruneFailed`: continue below.
3. **Name the commit.** `what_changed` (name = the Kustomization) shows the revision that
   started failing; `source_diff` reads the change.
4. **Read kustomize-controller's account.** `controller_logs` (controller
   `kustomize-controller`, filtered to the Kustomization) carries the full apply error,
   including webhook denials and RBAC refusals.
5. **By hand, reproduce the build** against the same commit: `kustomize build <path>` or
   `flux build kustomization <name> --path <path>`. A build error reproduces off-cluster in
   seconds. `flux diff kustomization <name> --path <path>` shows what would change.

# Common causes

- **A file in `resources:` was renamed or deleted** in the same commit; the most common
  build failure by far.
- **A patch whose target was renamed.** An inline strategic-merge patch fails the build
  (`no resource matches strategic merge patch`); a `patches[].target` selector that matches
  nothing is skipped silently, so the build stays green and the change never applies.
- **YAML indentation or a duplicate key** in a new manifest.
- **RBAC**: the service account Flux impersonates (`.spec.serviceAccountName`) lacks rights
  for a newly added kind.
- **An immutable field changed** (Deployment selector, Job template, Service `clusterIP`);
  server-side apply rejects the patch.
- **An admission webhook rejects the manifest**, or its backend is down under
  `failurePolicy: Fail`; see the admission webhook playbook.
- **A CRD and its first custom resource land in the same path** before the CRD is
  established; split them with `dependsOn`.

# Resolution

- **Revert the commit** that broke the path and apply it now with
  `flux -n <ns> reconcile kustomization <name> --with-source`. That unblocks every other
  resource in the same path at once.
- **Fix forward** once unblocked: restore the file, retarget the patch, grant the RBAC.
- **For an immutable field**, `.spec.force: true` makes Flux recreate the object when patching
  fails. Use it only for an object that tolerates being recreated, and remove it afterwards.
- **For a webhook outage**, restore the webhook backend rather than removing the webhook
  configuration; a removed policy webhook tends to stay removed.

# Not covered

- **HelmRelease failures.** A Kustomization that applies a HelmRelease can be Ready while
  the release inside it fails; see the HelmRelease playbooks.
- **What `.spec.prune` deletes, and when**, beyond the `PruneFailed` reason.
- **Argo CD manifest generation**, which surfaces as `ComparisonError` on the Application.
- **Why a health-check target is unhealthy**: use the workload playbooks.
- Git provider outages beyond identifying that the source, not the build, is at fault.
