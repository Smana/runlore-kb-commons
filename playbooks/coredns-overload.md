---
type: Playbook
title: CoreDNS overloaded, DNS lookups slow or timing out under load (CoreDNSLatencyHigh, i/o timeout)
description: DNS lookups take seconds or time out intermittently (i/o timeout, lookup ... on 10.x.x.10:53, read udp timeout) while CoreDNS is up, because its replicas are saturated or CPU-throttled, its upstream forward is slow or at max_concurrent (REFUSED), conntrack or per-interface packet limits drop UDP queries, or ndots search expansion multiplies the query rate; CoreDNSLatencyHigh or CoreDNSForwardLatencyHigh fire.
tags: [dns, coredns, kube-dns, latency, timeout, i/o-timeout, overload, saturation, cpu-throttling, ndots, search-domains, conntrack, nf_conntrack, udp, nodelocaldns, node-local-dns-cache, max_concurrent, forward, autoscaler, linklocal_allowance_exceeded, CoreDNSLatencyHigh, CoreDNSForwardLatencyHigh, CoreDNSErrorsHigh, coredns_dns_request_duration_seconds]
timestamp: "2026-12-31"
status: active
last_validated: "2026-12-31"
---

# Symptom

Applications log intermittent `i/o timeout` or `read udp ... i/o timeout` on lookups, requests
pause for multiples of 5 seconds (resolver retries), and errors rise with traffic and fall
without anyone acting. CoreDNS pods are Running. The community CoreDNS mixin fires
`CoreDNSLatencyHigh` (p99 of `coredns_dns_request_duration_seconds`) or
`CoreDNSForwardLatencyHigh`; `CoreDNSErrorsHigh` follows if CoreDNS starts answering `SERVFAIL`.

This entry is about capacity. Wrong answers (`NXDOMAIN`, `SERVFAIL` on every query, CoreDNS
down, a NetworkPolicy blocking port 53) are the DNS resolution playbook.

# Investigate

1. **Where is the time spent?** `query_metrics` on
   `histogram_quantile(0.99, sum by (le) (rate(coredns_dns_request_duration_seconds_bucket[5m])))`
   against the upstream share
   (`coredns_proxy_request_duration_seconds{proxy_name="forward"}` on current CoreDNS,
   `coredns_forward_request_duration_seconds` on older). Slow forwards with fast cache hits
   point upstream; both slow points at CoreDNS itself.
2. **Are CoreDNS pods saturated?** `query_metrics` on their CPU usage against limits and
   `container_cpu_cfs_throttled_periods_total`; `pod_status` for OOMKills and restarts; replica
   count against the cluster's size. Replicas packed on one node share its limits.
3. **Is the forward refusing?** `coredns_forward_max_concurrent_rejects_total` rising means the
   `forward` plugin's `max_concurrent` was reached and CoreDNS answers `REFUSED`;
   `coredns_proxy_healthcheck_failures_total` means upstreams are failing health checks.
4. **Who sends the queries?** `query_metrics` on `coredns_dns_requests_total` by `type` and
   `zone`, and `coredns_dns_responses_total` by `rcode`. A high `NXDOMAIN` share for names ending
   in the cluster's search domains is `ndots:5` expansion: every external name is tried against each search domain first, on both `A` and
   `AAAA`.
5. **Are packets dropped before CoreDNS?** On the node: `node_nf_conntrack_entries` against
   `node_nf_conntrack_entries_limit` (kernel log `nf_conntrack: table full, dropping packet`).
   On AWS, DNS to the VPC resolver is limited per network interface (1024 packets per second);
   the ENA driver's `linklocal_allowance_exceeded` counter (`ethtool -S`) counts the drops.
6. **Name the change.** `what_changed` and `incident_timeline`: a traffic increase, a new
   workload resolving external names in a loop, a CoreDNS resource change, nodes removed.

# Common causes

- **Too few CoreDNS replicas** for the query rate, or CPU limits that throttle them.
- **`ndots:5` amplification** from workloads calling external hostnames.
- **Clients that do not cache** and resolve on every request.
- **UDP conntrack races and table exhaustion** on busy nodes, which NodeLocal DNSCache was built to
  avoid.
- **Upstream resolver limits**, such as a per-interface packet limit when all CoreDNS replicas
  sit on one or two nodes.
- **A slow upstream**, so queries pile up to `max_concurrent`.

# Resolution

- **Add capacity**: more replicas spread across nodes and zones (anti-affinity or topology
  spread), and a proportional autoscaler (the cluster-proportional-autoscaler's linear mode
  scales by cores and nodes). Remove CPU limits that throttle it, or raise them.
- **Cut the query rate**: `dnsConfig.options` `ndots: 1` or fully qualified names with a trailing
  dot on noisy workloads; client-side caching.
- **Deploy NodeLocal DNSCache** to answer from each node and avoid conntrack for most queries.
- **Spread upstream traffic** across more nodes when a per-interface resolver limit is the cause.

# Not covered

- **Wrong or missing answers**, CoreDNS down, loops and port 53 policies: the DNS resolution
  playbook.
- **Public DNS and external-dns records.**
- **Mesh DNS proxies** that answer before CoreDNS.
- Sizing numbers for a specific cluster, which depend on its query rate.
