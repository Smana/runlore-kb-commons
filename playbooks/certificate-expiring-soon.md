---
type: Playbook
title: cert-manager Certificate approaching expiry while still Ready, renewal not happening
description: CertManagerCertExpirySoon fires on a cert-manager Certificate that is still Ready, so renewal is failing or late; the Secret keeps the old certificate and TLS breaks at expiry unless renewal is unblocked or the consumer reloads.
tags: [certificates, cert-manager, tls, expiry, renewal, renewBefore, renewalTime, secret, ingress, webhook, cmctl, CertManagerCertExpirySoon, CertManagerCertNotReady, CertManagerAbsent, certmanager_certificate_expiration_timestamp_seconds]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

`CertManagerCertExpirySoon` (community cert-manager mixin, over
`certmanager_certificate_expiration_timestamp_seconds`) fires while the `Certificate` still
reports `READY=True`. Nothing is broken yet, which is why it gets ignored until it becomes an
outage at a predictable moment. Without `renewBefore`, cert-manager renews at two thirds of
the certificate's duration, so an expiry alert means renewal is already overdue.

# Investigate

1. **Read the Certificate's status.** `resource_spec` (kind `Certificate`) shows
   `.status.notAfter`, `.status.renewalTime` and the conditions; by hand,
   `kubectl -n <ns> describe certificate <name>`. `renewalTime` in the past with an unchanged
   `notAfter` means renewal is **attempted and failing**, not merely late.
2. **Look for the renewal attempt.** `list_resources` for `CertificateRequest`, `Order` and
   `Challenge` in the namespace, then `kube_events` on each. A failing renewal builds the same
   chain as a first issuance; if it stops at a Challenge, the challenge-stuck playbook applies.
3. **Check the controller.** `pod_status` in the cert-manager namespace, and
   `CertManagerAbsent`. A controller that is down renews nothing, silently. `pod_logs` reads
   its logs only if that namespace is in `investigation.pod_log_namespaces`.
4. **Compare the metric to the object.** `query_metrics` on
   `certmanager_certificate_expiration_timestamp_seconds` and
   `certmanager_certificate_renewal_timestamp_seconds` for every certificate: many renewals
   overdue at once point at the controller, one at its issuer or challenge.
5. **By hand, read the material actually served and stored.** RunLore cannot read Secrets.
   Renewal updates the Secret in place, so its `creationTimestamp` never moves; decode it:
   `kubectl -n <ns> get secret <tls-secret> -o jsonpath='{.data.tls\.crt}' | base64 -d | openssl x509 -noout -enddate`.
   Then the served one:
   `openssl s_client -connect <host>:443 -servername <host> </dev/null 2>/dev/null | openssl x509 -noout -dates`.
   A fresh Secret behind a stale served certificate means the consumer never reloaded.

# Common causes

- **cert-manager is down, crash-looping or lost RBAC** to write Secrets. Every certificate
  stops renewing at once and the alerts arrive weeks apart as each nears its own expiry.
- **Renewal fails for the reasons a first issuance fails**: DNS moved, the ACME HTTP-01 path
  is blocked, DNS-01 credentials rotated.
- **`renewBefore` too short** for how long issuance takes, leaving no room for retries.
- **The consumer never reloads**: an ingress controller, application or webhook server that
  reads the certificate once at startup.
- **Not managed by cert-manager at all**: imported by hand or by a process that stopped.

# Resolution

- **Restore the controller first** if cert-manager is down; that unblocks every certificate.
- **Fix the failing issuance** if renewal stops on the ACME chain; expiry is just the clock
  running out on it.
- **Force a renewal once the cause is fixed:** `cmctl renew <name> -n <ns>`. After a failed
  issuance cert-manager waits 1 to 32 hours (exponential, by default) before retrying;
  `cmctl renew` skips the wait. Check the Secret's material changed, not just `Ready`.
- **Fresh Secret, stale served certificate:** restart or reload the consumer, and record "does
  not reload certificates" as the defect.
- **Leave slack:** set `renewBefore` or `renewBeforePercentage` so a transient failure has
  room for retries.

# Not covered

- **Issuance that never succeeded** (never Ready): the challenge-stuck playbook.
- **Kubernetes control-plane and kubelet certificates** (`KubeClientCertificateExpiration`,
  `KubeletClientCertificateExpiration`): cluster PKI, a different lifecycle.
- **Certificates outside the cluster** (cloud load balancers, CDNs, managed certificates).
- **Application code that caches TLS material**: this entry names the symptom, not the fix.
- Choosing certificate lifetimes for a given CA's policy.
