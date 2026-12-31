---
type: Playbook
title: Flux HelmRelease Ready=False with UpgradeFailed or InstallFailed after a chart or values change
description: A Flux HelmRelease reports Ready=False with reason UpgradeFailed, InstallFailed or TestFailed shortly after a chart version bump or a values change, and FluxReconciliationFailure (a local alert name) fires; the Helm error string in the condition message is the diagnosis.
tags: [flux, helmrelease, helm, helm-controller, gitops, upgrade, install, FluxReconciliationFailure, UpgradeFailed, InstallFailed, TestFailed, ArtifactFailed, DependencyNotReady, Released, values, crds]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

A `HelmRelease` shows `READY=False` with a message like
`Helm upgrade failed for release <ns>/<name> with chart <chart>@<version>: <helm error>`, and
its `Released` condition is False. The trigger is almost always a chart version bump or a
values edit that landed in Git minutes earlier. Downstream it surfaces as probe failures,
gateway 5xx or `KubeDeploymentReplicasMismatch` on the workloads the chart owns.

Flux ships no alerting rules. `FluxReconciliationFailure` is a common local name for an alert
over `gotk_resource_info{ready="False"}` (kube-state-metrics custom resource state) or over
Flux notification-controller events; yours may differ.

# Investigate

1. **Read the conditions.** `gitops_resource_status` (kind `HelmRelease`); by hand,
   `kubectl -n <ns> get helmrelease <name> -o yaml`. Note which of `Ready`, `Released`,
   `TestSuccess`, `Remediated` is False and its reason: `InstallFailed`, `UpgradeFailed`,
   `TestFailed`, `ArtifactFailed`, `DependencyNotReady`. **The Helm error string in the
   message is the diagnosis**; the reason is only the category.
2. **Check whether it is already terminal.** `Stalled=True` with reason `RetriesExceeded` means
   helm-controller has stopped retrying. With the default of 0 retries this is normal after a
   single failure: continue here for the cause, then use the retries-exceeded playbook to
   restart the controller.
3. **Walk to the source** when the reason is `ArtifactFailed` or `DependencyNotReady`.
   `gitops_tree` shows the `HelmChart`, `HelmRepository` or `OCIRepository` and any
   `dependsOn` HelmRelease; the condition that matters is on that object.
4. **Name the change.** `what_changed` (name = the HelmRelease or its parent Kustomization)
   lists recent revisions. Compare `.status.lastAttemptedRevision` with the first entry of
   `.status.history` (newest first) for the from→to chart version; `source_diff` reads the
   chart or app diff between them.
5. **Read helm-controller's own account.** `controller_logs` (controller `helm-controller`,
   filtered to the release name) shows render errors, hook timeouts and admission denials.
6. **Find the object that failed after apply.** `kube_events` and `pod_status` in the target
   namespace: a hook Job that never completed, pods that crash, an admission rejection.
7. **By hand, read Helm's history:** `helm -n <storage-ns> history <release>`. The release name
   defaults to `[<targetNamespace>-]<name>` and the storage namespace to the HelmRelease's own
   (`.spec.releaseName`, `.spec.storageNamespace` override both). No new revision means the
   failure was pre-apply (rendering, values, CRDs), not post-apply.

# Common causes

- **Values contract change** in the new chart version: a key renamed, moved or newly required.
  The Helm error names the path.
- **A `valuesFrom` ConfigMap or Secret is missing**, or a key in it was renamed;
  helm-controller fails before rendering anything.
- **A CRD the new chart changed was never updated.** The default CRD policy
  (`.spec.install.crds` and `.spec.upgrade.crds`: `Create`) creates missing CRDs and never
  updates existing ones; `CreateReplace` is the opt-in that does.
- **A hook Job** (schema migration, pre-upgrade check) never completes, so Helm waits until
  `.spec.timeout` and marks the release failed.
- **An immutable field changed**: Deployment `.spec.selector`, Job `.spec.template`,
  StatefulSet `volumeClaimTemplates`. Helm cannot patch these in place.
- **An admission webhook** (policy engine, mesh injector, image verifier) rejects or times
  out on a rendered manifest. The Helm error names the webhook.
- **`TestFailed`**: `.spec.test.enable` runs chart tests after the upgrade, and a test pod
  failed; read its logs with `pod_logs`.

# Resolution

- **Revert in Git first.** Revert the commit that moved the chart or values, then
  `flux -n <ns> reconcile helmrelease <name> --with-source` to apply it now. A revert changes
  the chart or values, which also resets the failure counters.
- **Need the cluster healthy before the revert lands?**
  `helm -n <storage-ns> rollback <release> <revision>` restores the previous manifests, but
  helm-controller upgrades to desired state again on its next attempt. It buys minutes; it is
  not the fix.
- **Then fix forward:** correct the values path, set `crds: CreateReplace` or apply the CRD,
  unblock the hook Job, or recreate the object whose immutable field changed when that object
  tolerates recreation.

# Not covered

- **`Stalled=True` / `RetriesExceeded`**: restarting a controller that stopped retrying is the
  retries-exceeded playbook.
- **`another operation (install/upgrade/rollback) is in progress`**: a release stuck in
  `pending-install` or `pending-upgrade` has its own playbook.
- **Argo CD-managed Helm charts.** Argo renders with `helm template` and applies the output;
  there is no Helm release history to read or roll back.
- **Chart source outages** beyond what `ArtifactFailed` names (registry auth, OCI signature
  verification): diagnose on the source object.
- **Workload health after a successful release**: crash loops, probes and OOM have their own
  playbooks.
- Helm releases that Flux does not manage (manual `helm upgrade`, Helmfile, Terraform).
