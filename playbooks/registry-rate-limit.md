---
type: Playbook
title: Image pulls fail with 429 toomanyrequests because a container registry rate limit was reached
description: Pods across many nodes go ErrImagePull and ImagePullBackOff with "toomanyrequests" or HTTP 429 ("You have reached your pull rate limit") because a registry's pull rate limit for the cluster's shared egress addresses or credentials was exhausted, or the kubelet reports "pull QPS exceeded"; scale-ups and node replacements stall.
tags: [image, registry, rate-limit, toomanyrequests, 429, docker-hub, pull-rate-limit, ErrImagePull, ImagePullBackOff, nat-gateway, egress, mirror, pull-through-cache, imagePullSecrets, registryPullQPS, pull-QPS-exceeded, KubePodNotReady, KubeContainerWaiting, KubeDeploymentReplicasMismatch]
timestamp: "2026-12-31"
status: active
last_validated: "2026-12-31"
---

# Symptom

Pull failures that span **many workloads and nodes at once**, all against the same registry,
with an error like:

```
Failed to pull image "<image>": ... 429 Too Many Requests - Server message: toomanyrequests:
You have reached your pull rate limit ...
```

Pods sit in `ErrImagePull` then `ImagePullBackOff`; already-running pods are unaffected, so the
damage shows up on scale-ups, node replacements and rollouts. Docker Hub, for example, counts
pulls per 6-hour window per IPv4 address (or IPv6 /64) for anonymous clients and per account
when authenticated, and returns `ratelimit-limit` and `ratelimit-remaining` headers. Other
public registries have their own limits.

A different limit with a similar look is the kubelet's own: `registryPullQPS` (default 5) and
`registryBurst` produce `pull QPS exceeded` on one node, with no registry involved.

# Investigate

1. **Read the pull error.** `kube_events` on an affected pod: `toomanyrequests` or `429` names the
   registry limit; `pull QPS exceeded` is the kubelet.
2. **Measure the spread.** `query_metrics` on
   `kube_pod_container_status_waiting_reason{reason=~"ErrImagePull|ImagePullBackOff"}` by
   namespace and node. Many namespaces against one registry host is a rate limit; one image is
   more likely a missing tag (the image-pull playbook).
3. **Are pulls anonymous?** `resource_spec` on the pod and its ServiceAccount for
   `imagePullSecrets`. Anonymous pulls from nodes behind a shared NAT all count against the same
   few public addresses.
4. **What is pulling so much?** A large scale-up, a node group roll replacing many nodes at once,
   `imagePullPolicy: Always` on a frequently restarted workload, a DaemonSet rolling on every
   node, or CI runners in the cluster. `what_changed` and `incident_timeline` around the start.
5. **By hand, read the remaining quota** from the registry's headers, for Docker Hub with a token
   request and a `HEAD` on a manifest (a `HEAD` does not count as a pull).

# Common causes

- **Anonymous pulls of public images** from many nodes behind a few NAT addresses.
- **Mass node replacement** (upgrade, consolidation, spot reclaim) re-pulling every image.
- **`imagePullPolicy: Always`** with restarts or frequent rollouts.
- **CI or batch workloads** in the cluster pulling large images per run.
- **An authenticated account on a low tier**, sharing one limit across the cluster.

# Resolution

- **Stop the bleeding**: pause the mass rollout or node roll; existing pods keep running and
  pulls resume when the window resets.
- **Authenticate pulls** with a pull secret on the ServiceAccount so the account's limit, not the
  NAT address, is counted.
- **Mirror the images** into a registry you control, or use a pull-through cache, and point
  manifests at it. This is the durable fix, and pinning by digest stops surprise re-pulls of
  moved tags.
- **Prefer `imagePullPolicy: IfNotPresent`** for tagged releases, so cached images are reused.
- **For `pull QPS exceeded`**, raise `registryPullQPS` and `registryBurst` in the node
  configuration, or reduce how many pods start on one node at once.

# Not covered

- **Single-image pull failures** (wrong tag, missing credentials): the image-pull playbook.
- **Registry outages**, which return 5xx or time out rather than 429.
- **Cloud registry API throttling** of token or authorization calls.
- Registry pricing tiers and account management.
