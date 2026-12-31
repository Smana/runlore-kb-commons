---
okf_version: "0.1"
type: Index
title: RunLore Knowledge Commons
description: Generic, vendor-neutral OKF playbooks for common Kubernetes, GitOps and EKS failure classes, so a new RunLore deployment has something to ground an investigation on from day one.
---

# RunLore Knowledge Commons

An [OKF](https://github.com/GoogleCloudPlatform/knowledge-catalog) bundle of **generic**
playbooks covering failure *classes* that every Kubernetes platform hits: GitOps and Helm
reconciliation, workload crash, OOM, probe, rollout and batch problems, autoscaling, storage,
networking, certificates and secrets, node health, the API server and admission, the
infrastructure control planes that provision what workloads depend on, a few EKS-specific
failures, and attributing a failure to the change that caused it.

Load it as a second catalog root (`catalog.commons`), alongside your own catalog, so
`kb_search` returns something useful before you have written a single entry of your own.

## What these entries are, and what they are not

Every entry here is `type: Playbook` and carries **no `resource:` field**. That is
deliberate, and it has one concrete consequence:

- **They do not fire instant recall.** Recall applies a structural workload filter before
  any scoring: a resource-less entry can only agree with a request that itself carries no
  workload. Real Kubernetes alerts carry a namespace and a workload, so they never match an
  entry here.
- **They do ground investigations.** `kb_search` applies no structural filter. The model can
  find and cite any of these mid-loop, which is where their value is: they tell the
  investigation which tool to call next and which readings distinguish one cause from
  another. Each Investigate step names the RunLore tool and the `kubectl` equivalent.

For instant recall you need entries scoped to **your** workloads
(`resource: <namespace>/<name>`). Those are the entries RunLore drafts from your own
incidents. This bundle is the floor, not the goal.

## Scope discipline

Each entry ends with a **`# Not covered`** section, and it is not decoration. A confidently
wrong cached answer is worse than no answer at all, so every entry states the adjacent
failures it must not be applied to: crash loop vs OOMKill vs readiness failure, PV filling
up vs node disk pressure, DNS resolution vs CoreDNS overload. Read it before acting on an
entry.

Entries name alert conditions, condition reasons and event reasons in their `title`, `tags`
and `description` so a query built from an alert can find them. Where an alert name is not
part of an upstream rule bundle (Flux and Argo CD ship none; `KubeContainerOOMKilled` is a
common convention), the entry says so rather than implying a standard exists.

## Playbooks

### GitOps and Helm

- [Flux HelmRelease Ready=False with UpgradeFailed or InstallFailed after a chart or values change](playbooks/flux-helmrelease-upgrade-failed.md)
- [Flux HelmRelease Stalled=True with reason RetriesExceeded, no longer retrying](playbooks/flux-helmrelease-retries-exhausted.md)
- [Helm release stuck in pending-upgrade or pending-install, "another operation is in progress"](playbooks/helm-release-pending.md)
- [Flux Kustomization Ready=False with BuildFailed, ReconciliationFailed or HealthCheckFailed](playbooks/flux-kustomization-build-failed.md)
- [Argo CD Application health Degraded, often with sync status Synced](playbooks/argocd-application-degraded.md)
- [Argo CD Application stuck OutOfSync or flapping Synced and OutOfSync](playbooks/argocd-application-outofsync-stuck.md)

### Workloads

- [Pod in CrashLoopBackOff shortly after a deploy, container exiting on start](playbooks/pod-crashloopbackoff-after-deploy.md)
- [Container OOMKilled with exit code 137, working set at its memory limit](playbooks/container-oomkilled.md)
- [Pod Running but never Ready (0/1, zero restarts) because its readiness probe fails](playbooks/readiness-probe-failure.md)
- [Deployment rollout stuck with Progressing=False reason ProgressDeadlineExceeded](playbooks/deployment-rollout-stuck.md)
- [Pod stuck in ImagePullBackOff or ErrImagePull, image never pulled](playbooks/imagepullbackoff.md)
- [Image pulls fail with 429 toomanyrequests because a container registry rate limit was reached](playbooks/registry-rate-limit.md)
- [Pod blocked in Init:Error, Init:CrashLoopBackOff or Init:0/N because an init container fails or never exits](playbooks/init-container-failure.md)
- [Container stuck CreateContainerConfigError because a referenced Secret or ConfigMap key is missing](playbooks/container-config-error-missing-key.md)
- [Several workloads failing at once because an upstream dependency they call is down](playbooks/upstream-dependency-down.md)

### Batch and autoscaling

- [Kubernetes Job failed with BackoffLimitExceeded or DeadlineExceeded](playbooks/job-failed.md)
- [CronJob not starting Jobs, missed schedules, TooManyMissedTimes or JobAlreadyActive](playbooks/cronjob-missed-schedule.md)
- [HorizontalPodAutoscaler or KEDA ScaledObject not scaling, ScalingActive=False or stuck at maxReplicas](playbooks/hpa-keda-not-scaling.md)

### Storage

- [PersistentVolumeClaim stuck Pending and never bound, pod has unbound immediate PersistentVolumeClaims](playbooks/pvc-pending-unbound.md)
- [PersistentVolume filling up, KubePersistentVolumeFillingUp predicting no space left on device](playbooks/persistentvolume-filling-up.md)
- [Pod Pending with FailedScheduling "volume node affinity conflict" on a Bound PVC](playbooks/volume-node-affinity-conflict.md)

### Networking

- [In-cluster DNS resolution failing with NXDOMAIN, SERVFAIL or no such host via CoreDNS](playbooks/dns-resolution-failure.md)
- [CoreDNS overloaded, DNS lookups slow or timing out under load (CoreDNSLatencyHigh, i/o timeout)](playbooks/coredns-overload.md)
- [Connections time out because a NetworkPolicy silently drops them](playbooks/networkpolicy-denial.md)
- [Service has no ready endpoints, so callers get connection refused or 503](playbooks/service-no-endpoints.md)
- [Gateway API HTTPRoute or Ingress returning 5xx or no backends (Accepted=False, ResolvedRefs=False, 503)](playbooks/gateway-ingress-route-5xx.md)
- [Pod stuck ContainerCreating with FailedCreatePodSandBox because the CNI has no IP address to allocate](playbooks/cni-ip-address-exhaustion.md)

### Certificates and secrets

- [cert-manager Certificate not Ready with an ACME Order pending and a Challenge that never validates](playbooks/certmanager-challenge-stuck.md)
- [cert-manager Certificate approaching expiry while still Ready, renewal not happening](playbooks/certificate-expiring-soon.md)
- [ExternalSecret Ready=False with SecretSyncedError, or SecretStore not Valid, so the Secret stops syncing](playbooks/externalsecret-not-syncing.md)

### Nodes and scheduling

- [Node NotReady or Unknown (NodeStatusUnknown), its pods stranded until the unreachable taint evicts them](playbooks/node-notready.md)
- [Node MemoryPressure evicting pods with "The node was low on resource memory"](playbooks/node-memory-pressure-eviction.md)
- [Node DiskPressure evicting pods with "low on resource ephemeral-storage" and tainting the node](playbooks/node-disk-pressure-eviction.md)
- [Pod stuck Pending with FailedScheduling, 0/N nodes are available](playbooks/pod-unschedulable.md)
- [Karpenter or cluster-autoscaler fails to provision a node, pods stay Pending with Insufficient cpu or memory](playbooks/node-autoscaler-provisioning-failure.md)
- [Node drain stuck on "Cannot evict pod as it would violate the pod's disruption budget" (PDB at zero)](playbooks/pdb-blocking-drain.md)

### API server and admission

- [API requests fail with "failed calling webhook" because an admission webhook times out or is unreachable](playbooks/admission-webhook-failure.md)
- [Kubernetes API server returning 429 Too Many Requests (API Priority and Fairness), or client-side throttling](playbooks/apiserver-throttling-429.md)

### Infrastructure control planes

- [Crossplane managed resource Synced=False with ReconcileError, or Synced=True and Ready=False](playbooks/crossplane-managed-resource-not-ready.md)

### AWS (EKS)

- [EKS pod gets AccessDenied or no AWS credentials (IRSA or EKS Pod Identity misconfigured)](playbooks/aws-pod-credentials-irsa-pod-identity.md)
- [AWS load balancer targets unhealthy (Target.Timeout, Target.ResponseCodeMismatch) for EKS pods, 502 or 503 at the edge](playbooks/aws-load-balancer-target-unhealthy.md)

### Cross-cutting

- [Attributing a broken workload to the change that caused it, or to no change at all](playbooks/attributing-failure-to-a-change.md)

## Contributing

`index.md`, `log.md`, `README.md` and `CONTRIBUTING.md` are reserved bundle files and are
never indexed. Every file under `playbooks/` is an entry.

Validate before opening a PR. CI runs exactly these two checks:

```bash
go run github.com/Smana/runlore/cmd/lore@latest validate-kb playbooks
python3 hack/check-entries.py playbooks
```

New entries here must stay generic: no cluster names, namespaces, organisation names, account
IDs or addresses from your own network, and no `resource:` field. An entry tied to one platform's workloads
belongs in that platform's own catalog, not in the commons. See
[CONTRIBUTING.md](CONTRIBUTING.md).
