---
type: Playbook
title: Container stuck CreateContainerConfigError because a referenced Secret or ConfigMap key is missing
description: KubeContainerWaiting fires with reason CreateContainerConfigError (secret not found, couldn't find key in Secret, configmap not found); the pod is scheduled and the image pulled, but the kubelet cannot build the container config. When a controller produces the Secret, the real failure is on that producer, not the pod that alerted.
tags: [pod, container, secret, configmap, CreateContainerConfigError, CreateContainerError, secretKeyRef, configMapKeyRef, envFrom, credentials, rotation, external-secrets, crossplane, cert-manager, KubeContainerWaiting, KubePodNotReady, KubeDeploymentReplicasMismatch, KubeDeploymentRolloutStuck]
timestamp: "2026-08-03"
status: active
last_validated: "2026-12-31"
---

# Symptom

The pod shows `0/1 CreateContainerConfigError` (occasionally `CreateContainerError`), then
`KubePodNotReady`; `KubeContainerWaiting` follows after an hour. Three readings pin it down:
the pod **has a node** (not scheduling), the image is **already pulled** (not
`ImagePullBackOff`), and on a first start there are **no logs at all**. A non-zero restart
count means the reference used to resolve, so ask what removed it.

The pod events carry the answer verbatim, in one of three shapes:

```
Error: secret "<name>" not found
Error: couldn't find key <key> in Secret <ns>/<name>
Error: configmap "<name>" not found
```

The middle one is the one people misread: the object exists and one key in it does not. When
a controller generates that Secret, it is often a partial write by a producer that stopped
halfway, not a typo in the pod spec. `CreateContainerError` is the runtime refusing the create
for another reason (a bad mount, a name collision).

# Investigate

1. **Read the event text.** `pod_status` shows the waiting reason and message;
   `kube_events` (object = the pod) the full error. It names the object and, for the partial
   write, the key, which tells you which producer failed.
2. **Compare what is referenced with what exists.** `resource_spec` on the pod or its
   workload shows `env[].valueFrom` and `envFrom`. RunLore cannot read Secrets; by hand,
   `kubectl -n <ns> describe secret <name>` lists key names and sizes without values.
3. **Find the Secret's owner before touching it.** By hand,
   `kubectl -n <ns> get secret <name> -o jsonpath='{.metadata.ownerReferences}'` plus its labels
   and annotations. An owner means the Secret is generated: an `ExternalSecret`, a Crossplane
   connection secret, a cert-manager `Certificate`, an application operator. A hand edit is
   undone at the next reconcile and hides the real failure.
4. **Read the producer's conditions.** `resource_spec` and `kube_events` on the
   `ExternalSecret`, managed resource or `Certificate`. The real error is there and usually
   outside Kubernetes: the store denied the read, the provider's credentials expired, a cloud
   API refused the call (`cloud_what_changed failed_only=true` on the named resource).
5. **Did a deploy introduce the reference?** `what_changed` on the workload; a chart bump that
   renamed a key shows here.
6. **Size the blast radius.** Every workload mounting that Secret is affected, in other
   namespaces too if the producer replicates it.

# Common causes

- **A generated Secret written incompletely** by a half-failed producer. The object exists,
  so only the consuming pod notices.
- **The producer lost its own authentication** (expired token, rotated provider credential,
  broken workload identity): everything it produces breaks at once.
- **A credential rotation hit a cloud quota** (keys per principal), so the new credential was
  never issued; the Crossplane playbook covers proving which key is stale.
- **A chart upgrade renamed the key** that `secretKeyRef.key` names.
- **The object is in another namespace.** References never cross namespaces.
- **`envFrom` names a missing object** without `optional: true`.
- **Ordering**: the workload landed before its producer ran. This self-heals within a
  reconcile; if it has not, the producer is stuck.

# Resolution

- **If a deploy introduced the reference, revert it.**
- **Fix the producer, not the Secret**: restore its auth, correct its configuration, free the
  quota; then let it reconcile and confirm the key appears.
- **Hand-writing the missing key** restores service and is a legitimate stopgap, but call it a
  mitigation: the next reconcile overwrites it and it removes the visible evidence that the
  producer is broken.
- **A genuine key rename** belongs in Git, on the consuming workload.
- **Once the key exists**, the kubelet retries with backoff; deleting the pod is safe (it
  never ran) and faster.

# Not covered

- **`ImagePullBackOff` / `ErrImagePull`**: the image never arrived.
- **`CrashLoopBackOff` from a bad config value at runtime**: the container started and logs
  exist.
- **Producers in depth**: the ExternalSecret, Crossplane and cert-manager playbooks.
- **`FailedMount` on a Secret volume** whose key is missing, which holds the pod in
  `ContainerCreating`.
- **Admission-time rejections**, which stop the pod being created at all.
- Cloud IAM design, rotation strategy and quota increases.
