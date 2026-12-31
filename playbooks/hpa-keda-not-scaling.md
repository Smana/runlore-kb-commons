---
type: Playbook
title: HorizontalPodAutoscaler or KEDA ScaledObject not scaling, ScalingActive=False or stuck at maxReplicas
description: A workload does not scale with load because its HPA cannot read metrics (ScalingActive=False, FailedGetResourceMetric, missing request for cpu, FailedGetExternalMetric), is pinned at maxReplicas or minReplicas (ScalingLimited, KubeHpaMaxedOut, KubeHpaReplicasMismatch), or its KEDA ScaledObject is not Ready, paused or in fallback.
tags: [hpa, horizontalpodautoscaler, keda, scaledobject, autoscaling, metrics-server, external-metrics, ScalingActive, AbleToScale, ScalingLimited, FailedGetResourceMetric, FailedGetExternalMetric, FailedComputeMetricsReplicas, missing-request, TooManyReplicas, KEDAScalerFailed, Fallback, paused, KubeHpaMaxedOut, KubeHpaReplicasMismatch]
timestamp: "2026-12-31"
status: active
last_validated: "2026-12-31"
---

# Symptom

Load rises and replicas do not, or replicas stay high after load falls.
`KubeHpaReplicasMismatch` (desired differs from current for 15 minutes) or `KubeHpaMaxedOut`
(at `maxReplicas`) fires from kubernetes-mixin. The HPA's conditions say which:

- `ScalingActive=False`: it cannot compute a recommendation, usually a metric it cannot read.
  Events: `FailedGetResourceMetric`, `FailedGetPodsMetric`, `FailedGetObjectMetric`,
  `FailedGetExternalMetric`, `FailedComputeMetricsReplicas`.
- `AbleToScale=False`: it cannot read or update the target's scale (`FailedGetScale`,
  `FailedUpdateScale`).
- `ScalingLimited=True` (`TooManyReplicas`, `TooFewReplicas`): the recommendation is clamped to
  the min or max.

KEDA creates and drives an HPA named `keda-hpa-<scaledobject>`; the ScaledObject's own
`Ready`, `Active`, `Fallback` and `Paused` conditions sit above it.

# Investigate

1. **Read the HPA conditions and events.** `resource_spec` and `kube_events` on the HPA (for
   KEDA, `keda-hpa-<name>`). The event message names the metric and the error.
2. **Resource metrics (cpu, memory).** `missing request for cpu in container <c>` means a
   container has no request, so utilization is undefined and the HPA takes no action; a sidecar
   without requests is the usual culprit. `unable to fetch metrics from resource metrics API`
   means metrics-server (the `metrics.k8s.io` API) is down; `pod_status` on it.
3. **External or custom metrics.** `FailedGetExternalMetric` means the `external.metrics.k8s.io`
   adapter (for KEDA, its metrics API server) did not answer. `pod_status` on the adapter, and
   `query_metrics` for the source query it serves.
4. **KEDA's own view.** `resource_spec` on the `ScaledObject`: `Ready=False` with the scaler
   error, `Paused` (annotations `autoscaling.keda.sh/paused` or `paused-replicas`), `Fallback`
   active after `failureThreshold` failed polls. `kube_events` on it: `KEDAScalerFailed`,
   `KEDAScaleTargetActivationFailed`, `TriggerAuthenticationFailed`. `query_metrics` on
   `keda_scaler_detail_errors_total`, `keda_scaled_object_errors_total` and `keda_scaler_active`.
5. **Clamped by design?** Compare current replicas with `minReplicas` and `maxReplicas`
   (`ScalingLimited`), and check the scale-down stabilization window (300s by default) before
   calling slow scale-down a bug.
6. **Something else owns replicas?** `workload_ownership`: Git declaring `spec.replicas` on a
   workload the HPA owns makes each sync reset the count. A target scaled to 0 by hand
   deactivates a plain HPA (`ScalingActive=False`, `ScalingDisabled`).
7. **Name the change.** `what_changed` on the workload and the HPA or ScaledObject.

# Common causes

- **A container without a cpu or memory request**, often a newly injected sidecar.
- **metrics-server or the external metrics adapter down**, which stops every HPA that uses it.
- **A KEDA scaler that cannot reach or authenticate to its source** (queue, database,
  Prometheus), so the ScaledObject is not Ready or falls back to `fallback.replicas`.
- **`maxReplicas` reached**: the autoscaler is working; capacity or the limit is the question.
- **Unready pods count as using nothing** when the HPA scales up on cpu, which damps scale-out
  while a rollout is crash-looping.
- **GitOps resetting `spec.replicas`** on every sync.
- **A paused ScaledObject** left paused after maintenance.

# Resolution

- **Add requests to every container** the HPA's resource metric covers.
- **Restore metrics-server or the adapter**; every dependent HPA recovers at once.
- **Fix the scaler's connection or `TriggerAuthentication`**, then confirm `Ready=True` on the
  ScaledObject.
- **At `maxReplicas`**, raise it in Git only after checking the cluster can host the pods and
  downstream dependencies can take the load.
- **Remove `spec.replicas` from Git** for a workload an HPA or KEDA owns.
- **Unpause** a ScaledObject once you know who paused it.

# Not covered

- **New pods Pending for lack of nodes**: the unschedulable and autoscaler playbooks.
- **Vertical Pod Autoscaler** recommendations.
- **Tuning scaling behavior** (`behavior` policies, KEDA `pollingInterval`, `cooldownPeriod`)
  for a given workload.
- **KEDA ScaledJobs**, which create Jobs rather than scale a workload.
- Writing scaler queries or custom metrics adapter configuration.
