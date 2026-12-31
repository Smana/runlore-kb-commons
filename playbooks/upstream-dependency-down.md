---
type: Playbook
title: Several workloads failing at once because an upstream dependency they call is down
description: Several workloads crash at startup, fail readiness or return 5xx at the same moment with no change of their own, and their logs all name one host and port with connection refused or a timeout; the failure is that dependency (database, cache, broker, API), not the workload that alerted, so restarting the callers fixes nothing.
tags: [dependency, cascade, blast-radius, upstream, connection-refused, timeout, i/o-timeout, database, cache, redis, valkey, message-broker, api, startup, root-cause, KubePodCrashLooping, KubePodNotReady, KubeDeploymentReplicasMismatch, KubeStatefulSetReplicasMismatch, TargetDown]
timestamp: "2026-08-03"
status: active
last_validated: "2026-12-31"
---

# Symptom

Several pods degrade in the same minute (crash-looping at startup, failing readiness, serving
5xx) and have nothing in common except what they call. No deploy, config change or node event
on any of them. The decisive reading is one line in the callers' logs: the same `<host>:<port>`
with one of four errors that mean four different things:

- **`connection refused`**: the name resolved and nothing listens; the dependency's pods are
  gone, not ready, or listening elsewhere.
- **`i/o timeout`, `context deadline exceeded`**: packets dropped, or the destination too
  saturated to accept. Policy, firewall or saturation.
- **`no such host`**: resolution failed; a DNS or deleted-Service problem, not a down
  dependency.
- **an authentication error**: the dependency is up and rejecting you; a credential expired or
  rotated on one side.

# Investigate

1. **Establish the fan-out first.** `incident_timeline` and `pod_status` across namespaces show
   what else degraded, and when. Several unrelated workloads failing together is never a bug in
   all of them.
2. **Find the common target.** `logs_error_summary` or `query_logs` across the failing callers
   for the repeated host, port and error; `pod_logs` with `previous=true` on a crash-looping
   caller.
3. **Turn the host into an object.** `resource_spec` on the Service and `list_resources` for its
   EndpointSlices. No ready endpoints confirms the dependency has no backends.
4. **Treat the dependency as its own incident.** `pod_status` and `kube_events` for its pods:
   restarts, evictions, a full volume, lost quorum. Its symptom has its own playbook.
5. **Did it already recover while callers did not?** Clients that hold a dead connection pool
   or exit at startup stay broken. A healthy dependency with failing callers is a client
   problem, the one case where restarting callers is right.
6. **Rule out the impostors.** `network_drops` for the callers' namespace: denied flows to the
   dependency mean a NetworkPolicy, with the dependency healthy. `no such host` is the DNS
   playbook.
7. **Is it outside the cluster?** An external datastore or API outage arrives dressed as a
   Kubernetes incident. `cloud_resource_health` or the provider's status covers it;
   `cloud_what_changed` on a security group or the database instance catches a severed path.

# Common causes

- **The dependency restarted, upgraded or rescheduled**, and clients exit instead of retrying
  across the gap.
- **The dependency is down for its own reason**: OOM, eviction, full volume, failed upgrade,
  lost quorum.
- **The dependency is saturated**: it accepts no new connections while its liveness looks fine.
- **A rollout left its Service without ready endpoints** for seconds that callers treat as
  fatal.
- **A credential expired or was rotated on one side only.**
- **A NetworkPolicy, security group or firewall change** severed the path.
- **An external provider outage.**

# Resolution

- **Fix the dependency; do not restart the callers first.** Rolling callers while the
  dependency is down adds churn and changes nothing. Restart them only *after* the dependency
  is healthy, to clear clients stuck on dead connections.
- **Hand the incident to the dependency's playbook** once identified.
- **Durable fix in the caller:** retry with backoff instead of exiting at startup. A startup
  probe or a waiting init container is a mitigation.
- **Say which you did.** "Restarted the callers" against a dependency that had already
  recovered reads as a fix and is not one.

# Not covered

- **Diagnosing the dependency** once identified: crash loop, OOM, storage, quorum playbooks.
- **Starting from the Service object**: the no-endpoints playbook; the two meet in the middle.
- **NetworkPolicy denial and DNS failure**, ruled out here and explained there.
- **Retry, timeout and circuit-breaker design** in clients.
- **Service mesh failures**, where a sidecar refuses traffic and looks exactly like this.
- Whether a dependency should share a failure domain with its callers.
