---
type: Playbook
title: In-cluster DNS resolution failing with NXDOMAIN, SERVFAIL or no such host via CoreDNS
description: Workloads cannot resolve names (no such host, SERVFAIL, Temporary failure in name resolution) because CoreDNS is down, has no ready endpoints, forwards to a broken upstream, loops, or is blocked by a NetworkPolicy; CoreDNSDown, CoreDNSErrorsHigh or CoreDNSForwardErrorsHigh fire.
tags: [dns, coredns, kube-dns, resolution, nxdomain, servfail, resolv.conf, forward, upstream, loop, corefile, networkpolicy, port-53, CoreDNSDown, CoreDNSErrorsHigh, CoreDNSForwardErrorsHigh, CoreDNSForwardHealthcheckFailureCount, KubePodNotReady, TargetDown]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

Applications log `no such host`, `SERVFAIL`, `NXDOMAIN` or `Temporary failure in name
resolution`. The community CoreDNS mixin fires `CoreDNSDown`, `CoreDNSErrorsHigh` (SERVFAIL
share of `coredns_dns_responses_total`) or `CoreDNSForwardErrorsHigh`. At the workload it looks
like readiness failures, dependency timeouts and 5xx across unrelated services at once:
**breadth is the signal.**

This entry is about answers that are wrong or missing. Slow answers and timeouts under load
(latency alerts, `i/o timeout`, conntrack or packet-rate limits) are the CoreDNS overload
playbook.

# Investigate

1. **Cluster names, external names, or both?** By hand from an affected pod:
   `nslookup kubernetes.default.svc.cluster.local` and `nslookup example.com`. Cluster names
   failing points at CoreDNS or its Service; only external names failing points at the
   upstream. `query_metrics` on `coredns_dns_responses_total` by `rcode` gives the same split
   cluster-wide.
2. **Are CoreDNS pods running and backed by the Service?** `pod_status` in `kube-system`
   (label `k8s-app=kube-dns`): restarts, OOMKills, all replicas on one node.
   `list_resources` / `resource_spec` on the `kube-dns` EndpointSlice: no ready endpoints
   means every lookup fails whatever CoreDNS's own health.
3. **Read CoreDNS's logs.** `pod_logs` in `kube-system` if it is in
   `investigation.pod_log_namespaces`: `plugin/errors` lines, upstream errors on `forward`, and
   `Loop (...) detected`, which makes CoreDNS crash-loop at start.
4. **Read the Corefile and its history.** `resource_spec` on ConfigMap `kube-system/coredns`:
   the `forward . <upstream>` line, `rewrite`, `hosts` and stub zones. `what_changed` or
   `workload_ownership` shows whether a GitOps change touched it.
5. **Rule out a policy denial.** `network_drops` for the affected namespace: dropped UDP or
   TCP 53 to `kube-system` means a NetworkPolicy without a DNS egress rule. Only that
   namespace breaks, which makes it look application-specific.
6. **Check the client's resolver config.** By hand, `cat /etc/resolv.conf` in the pod; a custom
   `dnsPolicy` or `dnsConfig` can point it away from the cluster DNS Service.

# Common causes

- **CoreDNS down or crash-looping** after a bad Corefile, a forward loop or an OOMKill.
- **No ready endpoints** behind the `kube-dns` Service (all replicas unready, or a selector
  change).
- **Upstream resolver unreachable or failing**, so external names fail and cluster names work.
- **A forward loop**: the node's `/etc/resolv.conf` points at a local stub resolver (for
  example systemd-resolved's `127.0.0.53`) that CoreDNS inherits; the kubelet needs
  `--resolv-conf /run/systemd/resolve/resolv.conf` on such hosts.
- **A Corefile change**: wrong forward target, a `rewrite` or `hosts` stanza.
- **NetworkPolicy** denying port 53 egress in a namespace that just adopted default deny.
- **Node-local DNS cache unhealthy on some nodes**: failures follow node placement.

# Resolution

- **Restore CoreDNS** if it is down: revert the Corefile change in Git, fix the loop, raise
  the memory limit after an OOMKill.
- **Fix the upstream** when only external names fail; that is an infrastructure incident the
  cluster is reporting.
- **Add the DNS egress rule** to the NetworkPolicy: UDP and TCP 53 to the cluster DNS pods.
  Every default-deny namespace needs one.
- **Restart an unhealthy node-local cache** on the nodes where failures cluster.

# Not covered

- **Slow DNS, timeouts and dropped queries under load**: the CoreDNS overload playbook.
- **Public DNS records** created by external-dns, registrar delegation and propagation.
- **A name that resolves but whose Service has no endpoints**: the no-endpoints playbook.
- **NetworkPolicy denial in general**: this entry covers only port 53.
- **Service mesh DNS interception.**
- Host-level resolver configuration beyond the loop case.
