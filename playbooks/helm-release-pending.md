---
type: Playbook
title: Helm release stuck in pending-upgrade or pending-install, "another operation is in progress"
description: Every helm upgrade, install or Flux reconcile fails with "another operation (install/upgrade/rollback) is in progress" because the release's latest revision is stuck in pending-install, pending-upgrade or pending-rollback after Helm or helm-controller was killed mid-operation; the workloads may be fine while no change can deploy.
tags: [helm, helm-release, pending-upgrade, pending-install, pending-rollback, another-operation-in-progress, release-lock, helm-history, helm-rollback, helm-controller, flux, helmrelease, PendingRelease, sh.helm.release.v1, timeout, ci]
timestamp: "2026-12-31"
status: active
last_validated: "2026-12-31"
---

# Symptom

`helm upgrade` fails with
`Error: UPGRADE FAILED: another operation (install/upgrade/rollback) is in progress`, and
`helm -n <ns> history <release>` ends with a revision in `pending-upgrade`, `pending-install` or
`pending-rollback`. Helm records each revision as a Secret
(`sh.helm.release.v1.<release>.v<revision>`, labels `owner=helm`, `status=<status>`); a pending
latest revision acts as a lock that every later operation honours.

Under Flux the HelmRelease shows `Released=False` with reason `PendingRelease`. The running
workloads are often healthy: only change is blocked, which is why this gets noticed late.

# Investigate

1. **Read the release history.** By hand, `helm -n <storage-ns> history <release>`: the pending
   revision, its time, and the last `deployed` revision before it. RunLore cannot read the
   release Secrets; `list_resources` refuses Secrets by design.
2. **Find who was running it and why it stopped.** A CI job killed at its timeout, a
   `helm upgrade --wait` interrupted, a helm-controller pod restarted or OOMKilled mid-upgrade
   (`pod_status` on helm-controller, `kube_events` in its namespace). The pending time matches
   that event.
3. **Is something still running?** A pending revision less than a few minutes old may be a live
   operation; check for an active CI job or helm-controller reconcile before touching it.
4. **Under Flux, read the HelmRelease.** `gitops_resource_status` (kind `HelmRelease`) and
   `controller_logs` (controller `helm-controller`): current helm-controller versions unlock a
   stale pending release on their own by marking it `failed`
   (`Release unlocked from stale '<status>' state`) and then apply remediation.
5. **Check what the workloads run.** `pod_status` and `resource_spec` on the chart's workloads:
   did the interrupted upgrade half-apply (new image on some objects, old on others)?

# Common causes

- **A CI pipeline or operator killed mid-upgrade**, often by its own timeout shorter than
  Helm's `--timeout`.
- **helm-controller restarted mid-operation**: OOMKilled, evicted, its node replaced.
- **Two writers on one release**: a pipeline running `helm upgrade` on a release Flux also
  manages.
- **A hook or `--wait` that outlived the caller**, leaving no process to finish the record.

# Resolution

- **Prefer a rollback to the last deployed revision:**
  `helm -n <storage-ns> rollback <release> <last-deployed-revision>`. Rollback does not check
  the pending lock; it writes a new `deployed` revision on top, so the latest revision is no
  longer pending and later operations proceed. The stuck revision stays in history.
- **Under Flux, let helm-controller unlock it** on its next reconcile
  (`flux -n <ns> reconcile helmrelease <name>`), then use `--reset` if retries are exhausted
  (the retries-exceeded playbook).
- **A `pending-install` with no earlier revision** has nothing to roll back to. Uninstalling
  deletes the chart's resources, and PVCs the chart templates directly go with them unless
  annotated `helm.sh/resource-policy: keep`; decide on that before uninstalling and reinstalling.
- **Never delete the Secret of the deployed revision.** Removing only the pending revision's
  Secret is a last resort that makes Helm treat the previous revision as latest.
- **Stop the second writer**: one owner per release.

# Not covered

- **The upgrade error behind it** once unlocked: the HelmRelease upgrade-failed playbook.
- **Helm release history limits** (`--history-max`) and storage drivers other than Secrets.
- **Argo CD Helm applications**, which have no Helm release record.
- Helmfile, Terraform and other wrappers' own locking.
