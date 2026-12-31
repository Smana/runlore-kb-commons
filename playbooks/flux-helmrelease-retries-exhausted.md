---
type: Playbook
title: Flux HelmRelease Stalled=True with reason RetriesExceeded, no longer retrying
description: A Flux HelmRelease reports Stalled=True with reason RetriesExceeded ("Failed to upgrade after 1 attempt(s)"; "upgrade retries exhausted" in v2beta1), so helm-controller has stopped retrying, FluxReconciliationFailure stays firing and a plain flux reconcile does nothing.
tags: [flux, helmrelease, helm, helm-controller, gitops, stalled, Stalled, RetriesExceeded, RetriesExhausted, FluxReconciliationFailure, remediation, retries, reset]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

A `HelmRelease` has been `READY=False` far longer than one interval and its status no longer
moves. The tell-tale conditions:

- `Stalled=True`, reason `RetriesExceeded`, message such as
  `Failed to upgrade after 1 attempt(s)` or `Failed to install after 1 attempt(s)` (the
  v2beta1 API said `upgrade retries exhausted` / `install retries exhausted`).
- `.status.installFailures` or `.status.upgradeFailures` at or above
  `.spec.install.remediation.retries` / `.spec.upgrade.remediation.retries`.

The difference from an ordinary failure: `flux reconcile helmrelease` returns success but
nothing changes. helm-controller has given up on purpose. Both retry counts default to `0`, so
with default settings the **first** failure is already terminal.

# Investigate

1. **Confirm the terminal marker.** `gitops_resource_status` (kind `HelmRelease`); by hand,
   `kubectl -n <ns> get helmrelease <name> -o yaml`. `Stalled=True` with `RetriesExceeded` is
   the whole distinction; without it the release is still retrying and the upgrade-failed
   playbook applies.
2. **Recover the original Helm error.** The `Ready` and `Released` messages, and
   `controller_logs` (controller `helm-controller`, filtered to the release), carry the first
   failure. That is what needs fixing.
3. **Check it is not suspended.** `resource_spec` shows `.spec.suspend` first. A suspended
   release freezes its status too and is easily mistaken for a stalled one.
4. **Read the remediation settings.** `resource_spec` again: `.spec.install.remediation`,
   `.spec.upgrade.remediation` (`retries`, `strategy: rollback|uninstall`,
   `remediateLastFailure`) and `.spec.upgrade.strategy`. An upgrade remediation of `uninstall`
   means a failed attempt removed the release's workloads.
5. **Check for a wedged Helm release.** `Released=False` with reason `PendingRelease`, or by
   hand `helm -n <storage-ns> history <release>` ending in `pending-upgrade`,
   `pending-install` or `pending-rollback`, is a separate blocker; see the Helm pending
   playbook.
6. **Name the change that started it.** `what_changed` and the first entry of
   `.status.history` (newest first) give the revision that failed.

# Common causes

- **The underlying failure was never fixed**; retries ran out at the configured count, which
  by default is zero.
- **A transient failure became terminal**: a hook that timed out once, a webhook that was
  briefly unavailable, a CRD that was not yet established.
- **A Helm release left `pending-*`** by a killed helm-controller pod. Current helm-controller
  versions unlock a stale pending release by marking it `failed`; older ones and manual
  `helm` runs do not.

# Resolution

1. **Fix the original error first.** Resetting without fixing the cause re-exhausts the
   retries at once.
2. **Reset the counters:** `flux -n <ns> reconcile helmrelease <name> --reset` (sets
   `reconcile.fluxcd.io/resetAt`). `--force` (`reconcile.fluxcd.io/forceAt`) instead runs one
   install or upgrade regardless of counts. A plain `flux reconcile` does neither. The counters
   also reset on their own when the spec, the values or the chart version change, so a Git
   revert or fix-forward commit clears them without a manual reset.
3. **Watch the next attempt** with `gitops_resource_status`. Back in `Stalled` with the same
   message means the cause is still live.
4. **If transient failures keep stalling it**, raise `.spec.upgrade.remediation.retries` (and
   `.spec.install.remediation.retries`) in Git rather than resetting by hand each time.

# Not covered

- **The first, still-retrying failure** (`Stalled` absent): use the HelmRelease
  upgrade-failed playbook.
- **Diagnosing the Helm error itself.** This entry gets the controller retrying; the
  upgrade-failed playbook explains why the chart failed.
- **Clearing a `pending-*` release by hand**: the Helm pending playbook.
- **Argo CD**, which has no terminal remediation state; its retries live in
  `spec.syncPolicy.retry`.
- **Suspended releases.** `.spec.suspend: true` is a deliberate freeze; resuming it without
  knowing who suspended it can re-apply a change someone held back.
- Kustomization stalling: a different reconciler and remediation model.
