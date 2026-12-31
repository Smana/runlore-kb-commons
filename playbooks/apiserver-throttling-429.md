---
type: Playbook
title: Kubernetes API server returning 429 Too Many Requests (API Priority and Fairness), or client-side throttling
description: Controllers, operators and kubectl get HTTP 429 from the API server because API Priority and Fairness rejected their requests (queue-full, concurrency-limit, time-out in apiserver_flowcontrol_rejected_requests_total), or a client waits on its own rate limiter ("Waited for ... due to client-side throttling, not priority and fairness"); reconciles slow down cluster-wide and KubeAPITerminatedRequests may fire.
tags: [apiserver, kube-apiserver, 429, too-many-requests, throttling, apf, priority-and-fairness, flowschema, prioritylevelconfiguration, client-side-throttling, qps, burst, list, watch, controller, operator, apiserver_flowcontrol_rejected_requests_total, apiserver_request_total, apiserver_request_terminations_total, KubeAPITerminatedRequests, KubeAPIErrorBudgetBurn]
timestamp: "2026-12-31"
status: active
last_validated: "2026-12-31"
---

# Symptom

Two failures look alike from a controller's logs and have opposite fixes:

- **Server-side, APF**: requests fail with HTTP **429**; the response carries
  `X-Kubernetes-PF-FlowSchema-UID` and `X-Kubernetes-PF-PriorityLevel-UID` naming the flow
  schema and priority level that rejected it.
  `apiserver_flowcontrol_rejected_requests_total` rises with `reason` `queue-full`,
  `concurrency-limit`, `time-out` or `cancelled`.
- **Client-side**: no 429 at all. client-go logs
  `Waited for <duration> due to client-side throttling, not priority and fairness, request: <verb>:<url>`:
  the client's own QPS and burst limits are the bottleneck.

Either way, reconciles slow down and GitOps applies lag. No kubernetes-mixin rule targets 429s
directly; `KubeAPITerminatedRequests` is the closest, since APF rejections count as
terminations.

# Investigate

1. **Server or client?** A 429 in the error, or the `Waited for ... client-side throttling`
   message. `pod_logs` on the affected controller shows which.
2. **Which priority level rejects, and why?** `query_metrics` on
   `sum by (priority_level, flow_schema, reason) (rate(apiserver_flowcontrol_rejected_requests_total[5m]))`,
   with `apiserver_flowcontrol_current_inqueue_requests`,
   `apiserver_flowcontrol_request_wait_duration_seconds` and
   `apiserver_flowcontrol_priority_level_seat_utilization`. Rejections in `workload-low` or
   `global-default` from one flow schema point at one client.
3. **Who is the heavy client?** `query_metrics` on `apiserver_request_total` by `verb`,
   `resource` and `code`, and on the client side `rest_client_requests_total` by job. A burst of
   unpaginated `LIST` calls on a large resource (pods, events, secrets, custom resources) is the
   usual offender: one such call costs many seats.
4. **By hand, read APF's live state:**
   `kubectl get --raw /debug/api_priority_and_fairness/dump_priority_levels` (also
   `dump_queues`, `dump_requests`), and `kubectl get flowschemas,prioritylevelconfigurations`.
5. **Is the server just slow?** Rising API latency (etcd, an aggregated API, a slow admission
   webhook) holds seats longer and causes rejections without any client changing. Check
   `apiserver_request_duration_seconds` and the admission webhook playbook.
6. **Name the change.** `what_changed` around the start: a new operator, a controller upgrade, a
   CronJob that lists the whole cluster, a large increase in objects.

# Common causes

- **A controller or operator listing without pagination** or re-listing in a loop after watch
  errors.
- **Many clients sharing one flow schema** (for example every operator under the same service
  account group) so one noisy one starves the rest.
- **A large object count** (events, CRDs at scale) making each list expensive.
- **Slow API requests** from etcd or webhook latency, so seats stay occupied.
- **Client-side QPS and burst too low** for a controller managing many objects (client-side
  throttling only).

# Resolution

- **Fix the heavy client**: pagination (`limit` and `continue`), informers and watches instead of
  polling, backoff on errors. This is the durable fix for server-side 429.
- **Isolate it**: a dedicated FlowSchema and PriorityLevelConfiguration for the noisy client
  protects the others. Changing the built-in objects is overwritten unless
  `apf.kubernetes.io/autoupdate-spec: "false"` is set, so prefer new objects.
- **For client-side throttling**, raise the controller's own QPS and burst flags; the server is
  not the bottleneck.
- **Fix the latency source** when rejections follow slow requests.

# Not covered

- **Managed control-plane scaling and etcd health**, which the provider operates.
- **Cloud API throttling** (AWS `ThrottlingException`, rate exceeded) from a controller's cloud
  calls: a different limit, named in the controller's own error.
- **Aggregated API servers** failing (`KubeAggregatedAPIErrors`).
- Writing controllers that use informers correctly.
