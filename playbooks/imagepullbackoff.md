---
type: Playbook
title: Pod stuck in ImagePullBackOff or ErrImagePull, image never pulled
description: A container never starts because the kubelet cannot pull its image (manifest unknown, unauthorized, denied, toomanyrequests, registry unreachable), so the pod sits in ErrImagePull then ImagePullBackOff; KubePodNotReady fires, then KubeContainerWaiting after an hour.
tags: [pod, container, image, registry, imagepullbackoff, ImagePullBackOff, ErrImagePull, InvalidImageName, imagePullSecrets, manifest-unknown, unauthorized, toomanyrequests, rate-limit, KubeContainerWaiting, KubePodNotReady, KubeDeploymentReplicasMismatch, KubeDeploymentRolloutStuck]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

The pod shows `ErrImagePull` on the first attempts, then `ImagePullBackOff` as the kubelet
backs off. The container never ran, so there are **no logs**, not even with `--previous`; all
evidence is in events. `KubePodNotReady` fires first; `KubeContainerWaiting` (kubernetes-mixin)
only after a waiting reason has lasted an hour. New rollouts stall behind it while old pods
keep serving, so it often goes unnoticed until the old ReplicaSet scales down.

# Investigate

1. **Read the registry's error.** `kube_events` (object = the pod) or `pod_status`: the
   `Failed to pull image` event carries it verbatim and tells the causes apart:
   - `manifest unknown`, `not found`: the tag or digest does not exist.
   - `unauthorized`, `authentication required`, `no basic auth credentials`: credentials
     missing or wrong.
   - `denied`: credentials valid, but not for this repository.
   - `toomanyrequests` or HTTP 429: registry rate limit; see the registry rate-limit playbook.
   - `dial tcp ... i/o timeout`, `no such host`: network or DNS to the registry.
   - `InvalidImageName`: the reference does not parse.
2. **Read the exact reference.** `resource_spec` on the pod or workload shows `image`; compare
   it character by character with the registry. A typo in the host or project path is common
   and invisible at a glance.
3. **Check the pull secret is attached.** `resource_spec` shows `spec.imagePullSecrets` and the
   ServiceAccount; the named Secret must exist **in the same namespace** (`list_resources`
   refuses Secrets, so check by hand with `kubectl -n <ns> get secret <name>`).
4. **One node or all?** `pod_status` shows the node per pod. A single failing node points at
   its network, proxy or runtime config, not the image.
5. **Did the tag move?** `what_changed` on the workload: a tag bump that landed before the
   image was pushed is the classic GitOps case. For a mutable tag (`latest`, `main`), a
   retagged or garbage-collected image breaks pods that were fine an hour ago.
6. **If the registry is unreachable**, `network_drops` shows denied egress from the node or
   namespace.

# Common causes

- **The tag was never pushed**: the manifest bump and the image build are separate pipelines
  and the build failed.
- **`imagePullSecrets` missing** in the namespace (new namespaces rarely inherit it), or naming
  a Secret that does not exist.
- **Expired registry credentials**, or a broken refresh for a short-lived cloud registry token.
- **Public registry rate limits** on anonymous pulls from shared egress addresses.
- **Registry unreachable**: DNS, egress firewall, proxy, or the registry is down.
- **`imagePullPolicy: Always`** on a node with no route to the registry, where the cached image
  would otherwise have worked.

# Resolution

- **Wrong tag:** correct it in Git, or re-run the build that should have pushed it. Prefer
  digests or immutable tags.
- **Missing or expired credentials:** create or refresh the pull Secret in the workload's
  namespace and attach it to the ServiceAccount so new workloads inherit it.
- **Rate limit:** authenticate pulls or mirror the image into a registry you control.
- **Registry unreachable:** an infrastructure incident; the workload is a symptom.
- **Do not delete the old, still-serving pods** to retry the pull: that trades a stalled
  rollout for an outage.

# Not covered

- **The image pulled and the container crashes**: the crash-loop playbook.
- **`Init:ImagePullBackOff`**: same diagnosis, but it blocks before the main container; the
  init-container playbook.
- **Signature or policy rejections at admission** (Cosign, Kyverno): the pod is usually never
  created; the admission webhook playbook.
- **Building or publishing the image**, and fixing the CI pipeline.
- Per-cloud credential-helper configuration on nodes.
