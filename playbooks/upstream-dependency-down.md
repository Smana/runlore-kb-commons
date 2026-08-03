---
type: Playbook
title: Workload failing because an upstream dependency it calls is down
description: Several workloads crash, fail readiness, or return 5xx at the same moment while nothing about them changed; their logs all name one host and port with connection refused or a timeout, and the failure is that dependency rather than the workload that alerted. The alert fires on the caller, so the obvious fix is applied to the wrong object.
tags: [dependency, cascade, blast-radius, upstream, connection-refused, timeout, database, cache, redis, valkey, message-broker, api, startup, root-cause, KubePodCrashLooping, KubePodNotReady, KubeDeploymentReplicasMismatch, KubeStatefulSetReplicasMismatch, TargetDown]
timestamp: "2026-08-03"
status: active
last_validated: "2026-08-03"
---

# Symptom

Several pods degrade at the same moment — crash-looping at startup, failing readiness, or
serving 5xx — and they have nothing in common except the thing they all talk to. No deploy,
no config change, no node event on any of them.

The decisive reading is one line in the caller's logs: the same `<host>:<port>` repeated,
with one of four errors that point at four different problems.

- **`connection refused`** — the name resolved and the destination answered "nothing is
  listening here". The dependency's pods are gone, not ready, or listening elsewhere.
- **`i/o timeout` / `context deadline exceeded`** — packets are being dropped or the
  destination is too overloaded to accept a connection. Policy, firewall, or saturation.
- **`no such host`** — resolution failed. Not a down dependency; a DNS or deleted-Service
  problem.
- **an authentication or permission error** — the dependency is up and rejecting you. A
  credential expired or was rotated on one side.

Read which one you have before deciding anything. Only the first two, and part of the third,
belong to this playbook.

# Investigate

1. **Establish the fan-out before reading any single pod in depth.** Look at what else is
   unhealthy and whether it spans namespaces. The *shape* of the blast radius identifies the
   cause faster than any one workload's logs — several unrelated workloads failing in the
   same minute is never a bug in all of them.
2. Take the host and port out of the failing logs and turn it into an object:
   `kubectl -n <ns> get svc <name>`, then
   `kubectl -n <ns> get endpointslice -l kubernetes.io/service-name=<name>` (or the older
   `get endpoints <name>`, still served but deprecated). An empty endpoint list confirms the
   dependency has no ready backends and closes the investigation on the caller's side.
3. From here, **treat the dependency as its own incident**: are its pods running and ready,
   did they restart, were they evicted, is its volume full, did it lose quorum or a leader.
   Whatever its symptom is, that symptom has its own playbook.
4. Check whether the dependency already recovered and the callers did not. Many clients hold
   a broken connection pool, or exit at startup rather than retrying. A healthy dependency
   with still-failing callers is a **client** problem, and the fix there is a restart of the
   callers — which is the only situation where restarting them is right.
5. Rule out the two impostors, which look identical from the caller:
   - a **NetworkPolicy** that started dropping the traffic — the dependency is healthy, and
     the same connection works from a pod in an unrestricted namespace;
   - a **DNS failure** — the name does not resolve at all, so nothing was ever attempted.
6. When the error is an auth failure, check credentials before declaring an outage. A rotated
   password or an expired token produces a perfect "dependency down" pattern with a
   completely healthy dependency, and restarting anything makes it worse.
7. Note whether the dependency is inside the cluster at all. An external datastore or API
   outage arrives dressed as a Kubernetes incident, and no amount of cluster evidence will
   explain it.

# Common causes

- The dependency was restarted, upgraded, or rescheduled, and its clients do not tolerate the
  gap — they exit at startup instead of retrying.
- The dependency is genuinely down for its own reason: OOM, eviction, a full volume, a failed
  upgrade, lost quorum.
- The dependency is up but saturated. It accepts no new connections, so callers time out
  while its own liveness looks fine — the worst version of this failure to read.
- The dependency's Service has no ready endpoints during a rollout, and callers with no retry
  treat a few seconds as fatal.
- A credential the callers use expired, or was rotated on one side only.
- A NetworkPolicy or firewall change severed the path. The dependency never noticed and shows
  nothing at all.
- The dependency is external to the cluster and its provider is having an outage.

# Resolution

- **Fix the dependency. Do not restart the callers first.** Rolling the callers is the reflex
  under pressure, it produces churn and noise, and it changes nothing while the dependency is
  down. It has exactly one legitimate use, in the order that matters: *after* the dependency
  is healthy, to clear clients stuck on dead connections.
- Once identified, the dependency owns the incident. Switch to its playbook and its evidence;
  the callers stop being interesting.
- If callers crash because a dependency is merely slow to start, the durable fix is in the
  caller — retry with backoff instead of exiting. A startup probe or an init container that
  waits is a mitigation for the same thing, not a fix for it.
- Say plainly which of the two you did. "Restarted the callers" against a dependency that had
  already self-healed reads as a fix in the timeline and is not one, and it teaches the next
  responder the wrong lesson.

# Not covered

- **Diagnosing the dependency once you have identified it.** Crash loop, OOM, eviction,
  storage, quorum — each has its own playbook, and this entry ends where they begin.
- **`Service has no endpoints`** as a starting point. That playbook enters from the Service
  object; this one enters from the caller's logs. They meet in the middle.
- **NetworkPolicy denial** and **DNS resolution failure**, which are ruled out here and
  explained there.
- **Retry, timeout, and circuit-breaker design** in the client application.
- **Service mesh failures**, where a sidecar can refuse traffic with the dependency entirely
  uninvolved, and the error surfaces on the caller looking exactly like this.
- **Third-party and cross-cluster API outages**, beyond confirming the dependency is outside
  the cluster and the evidence is too.
- **Whether a dependency should share a failure domain with its callers at all** — a design
  question that this failure keeps asking and that no incident is the place to answer.
