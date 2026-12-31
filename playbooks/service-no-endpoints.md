---
type: Playbook
title: Service has no ready endpoints, so callers get connection refused or 503
description: A Service name resolves but its EndpointSlices hold no addresses or only ready=false ones, so callers get connection refused, the Ingress or gateway returns 502 or 503, and TargetDown fires; the selector matches no ready pods, the workload is at zero replicas, or targetPort matches no container port.
tags: [network, service, endpoints, endpointslice, selector, targetPort, ready, publishNotReadyAddresses, headless, ingress, connection-refused, 503, no-healthy-upstream, TargetDown, KubePodNotReady, KubeDeploymentReplicasMismatch, KubeStatefulSetReplicasMismatch]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

The Service's EndpointSlices (label `kubernetes.io/service-name=<svc>`) hold no addresses, or
only addresses with `ready: false`; the deprecated `kubectl get endpoints` shows `<none>`.
Callers get `connection refused` (kube-proxy has no backend), an Ingress or gateway returns
502 or 503 (`no healthy upstream` on Envoy-based proxies), and `TargetDown` fires for scrape
targets behind it.

The DNS name resolves normally, which is what makes it confusing: resolution works and
reachability does not.

# Investigate

1. **Read the Service and its slices.** `resource_spec` on the Service (selector, `port`,
   `targetPort`, `publishNotReadyAddresses`) and `list_resources` / `resource_spec` on its
   EndpointSlices: no endpoints, or endpoints with `ready: false`?
2. **Do pods match the selector, and are they Ready?** `pod_status` in the namespace. No
   matching pods is a labelling or scale problem; matching pods that are not Ready explain the
   empty list completely, and the readiness, crash-loop or unschedulable playbook applies.
3. **Compare ports.** `targetPort` must match a `containerPort` **name or number** on the pod
   (`resource_spec` on the pod). A named `targetPort` the container does not declare yields no
   endpoints and no error anywhere.
4. **Is the workload at zero?** `resource_spec` on the Deployment or StatefulSet shows
   `replicas` first; `workload_ownership` names who owns it (GitOps, an HPA, a KEDA
   ScaledObject).
5. **Name the change.** `what_changed` on the workload and the Service: a label refactor, a
   chart change to common labels, a renamed port.
6. **No selector at all?** The EndpointSlices are written by hand or by another controller;
   find that writer.

# Common causes

- **Every backing pod is not Ready**: failing readiness, a crash loop, a rollout in progress.
  The most common cause by far; the Service is only reporting it.
- **Zero replicas**: scaled down, all pods Pending, or an autoscaler with a minimum of 0
  (KEDA `minReplicaCount: 0`, HPA scale to zero) idling the workload.
- **Selector and labels drifted apart** in a refactor.
- **`targetPort` names a container port** that was renamed or removed.
- **Service and pods in different namespaces**: selectors never cross namespaces.
- **A headless Service** for peer discovery without `publishNotReadyAddresses: true`, so
  StatefulSet peers cannot see each other before Ready and bootstrap deadlocks.

# Resolution

- **If the pods are unready, fix the pods.** The Service needs no change.
- **Realign selector and labels in Git**, changing one side deliberately.
- **Correct `targetPort`** to the declared port name or number.
- **Scale back up if replicas are zero, and find out who scaled it**: a surprise zero is
  usually a symptom (an autoscaler at its minimum, a failed rollout, a prune).
- **For a selector-less Service**, restore whatever writes its EndpointSlices.

# Not covered

- **DNS failures**: the name does not resolve; the DNS playbook.
- **Starting from the caller's log** (`connection refused` to one host): the upstream-dependency
  playbook arrives here.
- **Why the pods are unready**: the readiness, crash-loop and scheduling playbooks.
- **Gateway or Ingress route problems above the Service**: the route 5xx playbook.
- **kube-proxy or eBPF datapath failures** with endpoints present.
- **NetworkPolicy denial**, which drops packets rather than refusing them.
