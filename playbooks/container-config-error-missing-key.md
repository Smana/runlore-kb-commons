---
type: Playbook
title: Container stuck CreateContainerConfigError because a referenced Secret or ConfigMap key is missing
description: KubeContainerWaiting fires with reason CreateContainerConfigError - the pod is scheduled and the image is pulled, but the kubelet cannot assemble the container config because an env var or volume references a key that is not there. When the Secret is produced by a controller, the real failure is on that sibling resource, not on the pod that alerted.
tags: [pod, container, secret, configmap, CreateContainerConfigError, CreateContainerError, secretKeyRef, configMapKeyRef, envFrom, credentials, rotation, iam, quota, external-secrets, crossplane, KubeContainerWaiting, KubePodNotReady, KubeDeploymentReplicasMismatch, KubeDeploymentRolloutStuck]
timestamp: "2026-08-03"
status: active
last_validated: "2026-08-03"
---

# Symptom

`kubectl -n <ns> get pods` shows `0/1  CreateContainerConfigError` (occasionally
`CreateContainerError`). `KubeContainerWaiting` fires with that reason and
`KubePodNotReady` follows.

Three readings pin it down immediately, and together they exclude most other failures:

- the pod **has a node** — this is not a scheduling problem;
- the image is **already pulled** — this is not `ImagePullBackOff`;
- on a first start, the restart count is **0** and there are no logs at all, not even with
  `--previous`. The container was never created, so every piece of evidence is in events.
  A container that ran *before* the key went missing breaks this third reading: it restarts,
  fails to be recreated, and `--previous` still holds the logs of the instance that worked.
  A non-zero restart count here means the reference used to resolve — so ask what removed it.

`kubectl -n <ns> describe pod <pod>` carries the answer verbatim, in one of three shapes:

```
Error: secret "<name>" not found
Error: couldn't find key <key> in Secret <ns>/<name>
Error: configmap "<name>" not found
```

The middle one is the interesting case and the one people misread. The object exists; one
key inside it does not. When a controller generates that Secret, this is often a **partial
write** — the producer got halfway and stopped — rather than a typo in the pod spec.

`CreateContainerConfigError` means the kubelet failed to build the config (missing
key/object). `CreateContainerError` means the runtime refused the create call for another
reason — a bad mount, a name collision. Different halves of the same step.

# Investigate

1. Read the event text before theorising. It names the object and, for the partial-write
   case, the exact key. That key name is what tells you which producer failed.
2. List what is actually in the object: `kubectl -n <ns> describe secret <name>` prints key
   names and byte counts without printing values. Compare against what the pod spec
   references (`kubectl -n <ns> get pod <pod> -o jsonpath='{.spec.containers[*].env}'` and
   `{.spec.containers[*].envFrom}`).
3. **Find out who owns that Secret before you touch it.**
   `kubectl -n <ns> get secret <name> -o jsonpath='{.metadata.ownerReferences}'` plus its
   labels and annotations. An owner reference or a controller annotation means the Secret is
   *generated* — by an external-secrets operator, a Crossplane connection secret, a
   cert-manager Certificate, or an application operator. Editing a generated Secret by hand
   is undone at the next reconcile and hides the real failure.
4. Go to the producer and read its conditions and events. This is where the actual error
   lives, and it is usually nothing to do with Kubernetes: the external store denied the
   read, the provider's credentials expired, or the cloud API refused to create the object.
5. When the producer talks to a cloud identity API, expect a **quota**, not a permission.
   Credential APIs cap objects per principal — a common one allows only two access keys per
   user — so a rotation that mints key N+1 without deleting key N fails while every policy
   involved is still correct. The tell is that nothing changed and it worked yesterday.
6. Establish the blast radius: everything mounting that Secret is affected, including
   workloads in other namespaces if the producer replicates it. Check before declaring this
   a single-pod problem.

# Common causes

- A generated Secret was written incompletely because the producing controller half-failed.
  The object exists, so nothing reports it as missing, and only the consuming pod notices.
- A credential rotation hit a per-principal object quota on the cloud side, so the new
  credential was never issued while the stale one still occupies the slot.
- The producer lost its own authentication — an expired token, a rotated provider
  credential, a broken workload-identity binding. Everything it produces breaks at once.
- A chart upgrade renamed the key, so `secretKeyRef.key` points at a name that no longer
  exists. This one *is* a typo pattern and shows up right after a version bump.
- The Secret or ConfigMap is in a different namespace. References never cross namespaces.
- `envFrom` naming an object that does not exist, without `optional: true`.
- Ordering — the workload was applied before its producer had run. This self-heals within a
  reconcile; if it has not, the producer is stuck and step 4 is the whole investigation.

# Resolution

- If a deploy introduced the reference, revert it — that is the reversible move and it is
  usually right.
- **Fix the producer, not the Secret.** Free the quota by deleting the stale credential the
  rotation left behind, restore the producer's auth, or correct its configuration; then let
  it reconcile and confirm the key appears.
- **Before deleting any credential, prove it is the stale one** — from its last-used record
  on the provider, never from its age or its name. The two look alike from Kubernetes, the
  live one is often the older one, and deleting it takes down every workload still holding
  it. This is a cloud object, not a Kubernetes one: no reconcile brings it back.
- Hand-writing the missing key does restore service and is a legitimate stopgap during an
  outage — but say plainly that it is a mitigation. It will be overwritten at the next
  reconcile, and it removes the only visible evidence that the producer is broken. Fix the
  producer in the same incident, not the next one.
- A genuine key rename belongs in Git, on the consuming workload.
- After the key exists, the kubelet retries with backoff. Deleting the pod is safe here — it
  never ran — and is faster than waiting.

# Not covered

- **`ImagePullBackOff` / `ErrImagePull`.** The image never arrived, so container config is
  never attempted. Different event, different playbook.
- **`CrashLoopBackOff` from a missing config value at runtime**, where the container started,
  read the value, disliked it and exited. There are logs in that case, and `--previous` has
  content.
- **Diagnosing the producer in depth.** For provider-issued connection secrets see the
  Crossplane managed-resource playbook; for TLS material see the cert-manager playbooks.
- **Secret-store integrations** (CSI secret drivers, external-secrets configuration) beyond
  identifying that the producer, not the pod, is at fault.
- **Cloud IAM policy design, credential rotation strategy, and quota-increase processes.**
- **Admission-time rejections** by a policy engine, which stop the pod being created at all
  rather than stopping its container from starting.
- **`FailedMount` on a volume that references a missing key**, which reports a mount failure
  and holds the pod in `ContainerCreating` instead.
