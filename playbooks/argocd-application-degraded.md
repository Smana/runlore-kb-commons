---
type: Playbook
title: Argo CD Application health Degraded, often with sync status Synced
description: An Argo CD Application reports health Degraded, often while Synced, because one managed child resource is unhealthy (a Deployment past ProgressDeadlineExceeded, a failed hook Job, a custom resource health check); alerts such as ArgoCDAppUnhealthy fire off argocd_app_info.
tags: [argocd, argo-cd, application, gitops, degraded, health, sync, ArgoCDAppUnhealthy, ArgoAppUnhealthy, ArgoCdAppUnhealthy, ArgoCDAppSyncFailed, ProgressDeadlineExceeded, hook, PreSync, PostSync, argocd_app_info]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

An Argo CD `Application` shows `Health: Degraded`. The common, confusing combination is
**`Sync: Synced` + `Health: Degraded`**: Argo applied exactly what Git asked for and the result
is unhealthy. That is a workload problem in GitOps clothing.

Argo CD ships no canonical alerting rules, so names vary: `ArgoCDAppUnhealthy`,
`ArgoAppUnhealthy` or `ArgoCdAppUnhealthy` usually derive from
`argocd_app_info{health_status="Degraded"}`, and `ArgoCDAppSyncFailed` from
`argocd_app_sync_total{phase!="Succeeded"}`.

# Investigate

1. **Find the child at fault.** `gitops_resource_status` (kind `Application`) and
   `gitops_tree` list the managed resources with their health; by hand, `argocd app get <app>`.
   Application health is the worst of its immediate children, so one Degraded child is enough.
2. **Did a sync land just before?** `what_changed` (name = the Application) shows recent
   syncs and revisions; `source_diff` reads the manifest or app change between them. By hand,
   `argocd app history <app>` and `argocd app diff <app> --revision <previous>`.
3. **Diagnose the child as an ordinary object.** `pod_status`, `kube_events` and `pod_logs`
   for a workload; `resource_spec` for its spec; `workload_ownership` to confirm which
   Application owns it and whether it has drifted live.
4. **Check whether a custom health check is deciding.** Degraded on a custom resource comes
   from a built-in check for known CRDs or a Lua script under
   `resource.customizations.health.<group>_<kind>` in the `argocd-cm` ConfigMap. A stale script
   can report Degraded on a healthy object.

# Common causes

- **A Deployment whose new pods never become Ready**: crash loop, failing readiness probe,
  OOMKill, image that will not pull. Argo reports it `Progressing` until
  `progressDeadlineSeconds` (600s by default) passes and `Degraded` only once the Deployment
  reports `ProgressDeadlineExceeded`; see the rollout-stuck playbook.
- **A failed hook** (`PreSync`, `Sync`, `PostSync`, `SyncFail` Job). A failed `PreSync` hook
  also blocks the rest of the sync.
- **A custom resource health check** reporting a real problem in the operator's domain (a
  `Certificate` not Ready, an operator CR in error).
- **Degradation with no sync at all**: an infrastructure event (node loss, dependency outage),
  not a deployment.

Not Degraded but often confused with it: a `LoadBalancer` Service or an Ingress stays
`Progressing` until `status.loadBalancer.ingress` is populated, and a PVC until it is `Bound`.

# Resolution

- **If a sync caused it**, revert the commit in Git and let Argo sync it. `argocd app rollback
  <app> <history-id>` is faster but Argo refuses it while automated sync is enabled; turning
  auto-sync off to roll back is a stopgap, and the Git revert is still the fix.
- **If nothing synced recently**, treat it as a workload incident and fix the child resource. A
  rollback will not help.
- **Re-run a failed hook** only after understanding why it failed; hooks that migrate data
  are often not idempotent.

# Not covered

- **OutOfSync that never converges**: a sync-state problem with its own playbook.
- **Diagnosing the child workload** beyond naming it: the crash-loop, OOM, probe and
  image-pull playbooks take over.
- **Flux**, which has no Application object or aggregated health.
- **ApplicationSet generators**, app-of-apps ordering and sync waves.
- **Writing custom Lua health checks**, only recognising that one is in play.
