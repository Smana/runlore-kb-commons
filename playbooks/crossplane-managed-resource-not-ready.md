---
type: Playbook
title: Crossplane managed resource stuck Synced=False or Ready=False
description: A Crossplane claim, composite, or managed resource never reaches Ready - Synced=False with reason ReconcileError, or Synced=True while Ready=False - so the external object it represents is never created or never finishes, and anything waiting on its connection secret stalls with no error of its own.
tags: [crossplane, managed-resource, composite, claim, xrd, composition, providerconfig, provider, Synced, Ready, ReconcileError, ReconcileSuccess, connection-secret, infrastructure, control-plane, iam, quota, throttling, KubeContainerWaiting, KubePodNotReady]
timestamp: "2026-08-03"
status: active
last_validated: "2026-08-03"
---

# Symptom

`kubectl get managed -A` (providers register their resources in a `managed` category) lists
SYNCED and READY per object. Pass `-A`: Crossplane v2 made managed resources namespaced, so
without it you see only the current namespace; where they are still cluster-scoped it costs
nothing. Two failures share that screen and have almost nothing in common:

- **`SYNCED=False`** — Crossplane could not reach the provider API, or the API rejected the
  request. The condition reason is `ReconcileError` and its message carries the provider's
  error verbatim. Waiting never helps. **This does not mean nothing exists.** It means the
  last reconcile failed, which is a different claim: a resource that synced once and now
  fails on update has a live external object behind it. Read `.status.atProvider` for an
  external ID before assuming otherwise — that one reading is what stands between you and
  deleting a database that is currently serving traffic (see Resolution).
- **`SYNCED=True, READY=False`** — the request was accepted and the external object exists
  but is not usable yet: still provisioning, or provisioned into a failed state. Waiting is
  sometimes exactly right here.

Read which of the two you have before doing anything else. The rest of this entry splits on
that reading.

There is no upstream alerting bundle for Crossplane. Names like `CrossplaneResourceNotReady`
are local conventions built over custom-resource-state metrics or the controller-runtime
metrics the providers expose — do not assume a standard rule exists. What usually fires first
is the *consumer's* alert: a pod stuck waiting on a connection secret that was never written.

# Investigate

1. `kubectl describe <kind> <name>` on the managed resource. `.status.conditions[]` gives
   Synced and Ready with reasons, and the provider's raw API error is in the Synced message.
   That string is the answer most of the time — read it before inspecting anything else.
2. If you started at a claim, walk down: claim → composite → managed resources. The claim's
   `.spec.resourceRef` names the composite; the composite lists its leaves in
   `.spec.crossplane.resourceRefs` (Crossplane v2) or `.spec.resourceRefs` (v1 and v2
   legacy cluster-scoped XRs, the only ones that still have claims). A single failing leaf makes everything above it not-Ready with a generic message,
   so **the top of the chain never tells you the cause.** The Crossplane CLI renders the
   whole chain at once: `crossplane resource trace <kind> <name>` (v2), or
   `crossplane beta trace` on v1 releases.
3. Classify the provider error, because the four classes have different fixes:
   - **quota / limit exceeded** — nothing is misconfigured, you are at a cap. Often a
     per-principal cap that rotation grew quietly by leaving old objects behind.
   - **access denied / not authorized** — the ProviderConfig's identity lacks the permission,
     or the permission is scoped to a name, path, or tag that changed.
   - **invalid parameter / validation** — the composition rendered something the API refuses:
     a name too long, a type unavailable in that region, an immutable field being changed.
   - **throttling / rate exceeded** — transient, and frequently caused by a *different*
     controller hammering the same account. Self-recovers; treat it as capacity, not config.
4. Check the provider itself, not just the resource: `kubectl get providers.pkg.crossplane.io`
   for install health, and the provider deployment's logs in Crossplane's namespace. A
   provider whose credentials expired fails **every** resource it owns simultaneously — the
   blast radius tells you whether to look at one resource or at the ProviderConfig.
5. Read the management and deletion policies before concluding anything: a resource
   configured to observe rather than create means "not Ready" describes an external object
   you do not own and may never have existed.
6. If the symptom that brought you here is a pod stuck on an incomplete connection secret,
   note the direction of causality — Crossplane writes connection details as the external
   resource becomes available, so a half-written secret means the resource half-succeeded.
   Fix it here, not on the pod.

# Common causes

- A provider API quota reached, most often on a per-principal object count that credential
  rotation grew without cleaning up.
- ProviderConfig credentials expired, rotated on one side only, or pointing at the wrong
  account, project, or subscription.
- A workload-identity or role binding broken by a rename, so the provider authenticates as
  nobody and every call is denied.
- The composition renders an invalid value, or tries to change a field the external API
  treats as immutable — creation succeeded once, and every update since has failed.
- The external object was deleted or edited outside Crossplane, and reconciliation now
  conflicts with reality on every pass.
- Intra-composition ordering: a resource references a status field of another that is not
  populated yet. Resolves itself in seconds; if it has not, the referenced resource is the
  actual failure.
- A provider package upgrade changed a field's schema or defaults, so specs that were valid
  before no longer render.
- Provider pod itself unhealthy, rate-limited, or out of memory, which looks like every
  resource failing at once.

# Resolution

- Fix what the provider's error says. Crossplane is reporting faithfully; it is very rarely
  the broken component, and time spent restarting it is time not spent on the cloud side.
- **Do not delete the managed resource to force a retry.** With the default deletion policy
  that deletes the external object too — and if it is a database, a bucket, or a key, the
  retry is not free. Check the deletion and management policies first, every time.
- Quota — remove the stale objects the cap is counting (the leftovers of previous rotations
  are the usual suspects) or raise the cap deliberately. **Prove an object is unused before
  deleting it**, from its own usage record on the provider side rather than from its age or
  its name. These are live cloud objects, not Kubernetes ones: deleting the wrong one is an
  immediate outage in whatever still uses it, and no reconcile brings it back. Raising the
  cap can be undone later; a deleted credential or key cannot.
- Credentials — fix the ProviderConfig or the identity binding once; everything that provider
  owns recovers together.
- Invalid or immutable field — correct it in Git. If the field is immutable externally, the
  resource has to be replaced, and that is a planned operation rather than an incident move.
- To retry after a fix, either wait for the poll interval or touch the object's metadata to
  produce a watch event. There is no rollback verb here; reverting the composition or the
  claim spec in Git is the equivalent.
- If the resource is paused, nothing will reconcile no matter what you fix. Check for a pause
  annotation before concluding the controller is broken.

# Not covered

- **Composition, XRD, and function-pipeline authoring.** Why a composition renders a
  particular value is a development question, not an incident one.
- **Provider package installation, upgrade, and dependency resolution.**
- **Cloud IAM policy design and quota-increase requests.**
- **The pod-side symptom of an incomplete connection secret** — the
  `CreateContainerConfigError` playbook covers what the consumer sees and how to recognise a
  partial write.
- **Other infrastructure control planes** (cloud-native operators, Terraform controllers).
  The failure *shape* is identical; the condition names are not.
- **Whether the external object actually works once Crossplane reports Ready.** Ready means
  the API said it was created, not that it serves traffic or accepts your credentials.
- **Deleting and recreating stateful external resources safely**, which is a data question
  well outside this entry.
