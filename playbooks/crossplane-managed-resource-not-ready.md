---
type: Playbook
title: Crossplane managed resource Synced=False with ReconcileError, or Synced=True and Ready=False
description: A Crossplane claim, composite or managed resource never reaches Ready (Synced=False with reason ReconcileError carrying the provider API error, ReconcilePaused, or Synced=True with Ready=False reason Creating or Unavailable), so the external object is never created or never finishes and consumers of its connection secret stall.
tags: [crossplane, managed-resource, composite, claim, xrd, composition, providerconfig, provider, Synced, Ready, ReconcileError, ReconcileSuccess, ReconcilePaused, Creating, Unavailable, connection-secret, crossplane.io/paused, deletionPolicy, managementPolicies, infrastructure, iam, quota, throttling, AccessDenied]
timestamp: "2026-08-03"
status: active
last_validated: "2026-12-31"
---

# Symptom

`kubectl get managed -A` lists SYNCED and READY per managed resource (`-A` matters: Crossplane
v2 managed resources are namespaced). Two failures share that screen:

- **`SYNCED=False`, reason `ReconcileError`**: the provider API was unreachable or rejected
  the request; the message carries its error verbatim. Waiting never helps. It does **not**
  mean nothing exists: a resource that synced once and now fails on update has a live external
  object. `.status.atProvider` and the `crossplane.io/external-name` annotation show it.
- **`SYNCED=True`, `READY=False`** (reason `Creating` or `Unavailable`): the request was
  accepted and the object exists but is not usable yet, or provisioned into a failed state.
  Waiting is sometimes right.

`ReconcilePaused` means the `crossplane.io/paused` annotation is set and nothing reconciles.
Crossplane ships no alert rules; what fires first is usually the consumer's alert, a pod
waiting on a connection secret that was never written.

# Investigate

1. **Read the conditions and pause state.** `resource_spec` on the managed resource shows
   `crossplane.io/paused` first, then Synced and Ready with reasons; `kube_events` on it
   carries the provider's raw error.
2. **From a claim or XR, walk down to the leaf.** One failing leaf makes everything above it
   not Ready with a generic message. The composite lists its leaves in
   `.spec.crossplane.resourceRefs` (v2) or `.spec.resourceRefs` (v1, and v2 `LegacyCluster`
   XRs, the only ones with claims). By hand, `crossplane resource trace <kind> <name>` (v2) or
   `crossplane beta trace` (v1) renders the chain.
3. **Classify the provider error**, because each class has a different fix:
   - **quota or limit exceeded**: nothing is misconfigured; you are at a cap, often one that
     credential rotation grew by leaving old objects behind.
   - **access denied**: the ProviderConfig's identity lacks a permission, or one scoped to a
     name, path or tag that changed.
   - **invalid parameter**: the composition rendered something the API refuses, or an
     immutable field is changing.
   - **throttling**: transient, often caused by another controller on the same account.
4. **See the call from the cloud side.** `cloud_what_changed` with the external name and
   `failed_only=true` lists the rejected API calls with their error codes (allow about 15
   minutes of audit-log lag).
5. **Check the provider, not just the resource.** `resource_spec` on
   `providers.pkg.crossplane.io` and `pod_status` in Crossplane's namespace (`pod_logs` if it
   is in `investigation.pod_log_namespaces`). Expired provider credentials fail **every**
   resource it owns at once.
6. **Read the policies before concluding anything.** `managementPolicies` limited to
   `["Observe"]` means the resource describes an object you do not own; `deletionPolicy`
   (`Delete` by default) decides what a delete does.
7. **Name the change.** `what_changed` on the owning GitOps object and `source_diff` for a
   composition or provider package bump.

# Common causes

- **A provider API quota reached**, often a per-principal count that rotation grew.
- **ProviderConfig credentials expired**, rotated on one side only, or aimed at the wrong
  account.
- **A workload-identity binding broken** by a rename, so every call is denied.
- **The composition renders an invalid or immutable-field change**: creation worked once and
  every update since fails.
- **The external object was changed outside Crossplane** and conflicts on every pass.
- **A provider upgrade changed a field's schema or defaults.**
- **The provider pod is unhealthy or out of memory**, which looks like everything failing.

# Resolution

- **Fix what the provider's error says.** Crossplane is reporting faithfully; restarting it
  rarely helps.
- **Do not delete the managed resource to force a retry.** With `deletionPolicy: Delete` that
  deletes the external object too, and for a database, bucket or key the retry is not free.
- **Quota:** remove what the cap is counting, or raise the cap. **Prove an object is unused
  before deleting it**, from its own last-used record on the provider, never from its age or
  name; the live one is often the older one and no reconcile brings a deleted credential back.
  Raising the cap can be undone later.
- **Credentials:** fix the ProviderConfig or identity binding once; everything recovers
  together.
- **Invalid or immutable field:** correct it in Git. Replacing an externally immutable
  resource is a planned operation, not an incident move.
- **To retry after a fix**, wait for the poll interval or annotate the object to trigger a
  watch event; reverting the claim or composition in Git is the rollback.
- **If paused**, remove `crossplane.io/paused` once you know who set it and why.

# Not covered

- **Composition, XRD and function authoring.**
- **Provider package installation and dependency resolution.**
- **The pod-side symptom** of an incomplete connection secret: the
  `CreateContainerConfigError` playbook.
- **Other infrastructure controllers** (cloud operators, Terraform controllers): same shape,
  different condition names.
- **Whether the object works once Ready**: Ready means the API created it, not that it serves.
- Cloud IAM policy design and quota-increase requests.
