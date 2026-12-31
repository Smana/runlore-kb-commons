---
type: Playbook
title: cert-manager Certificate not Ready with an ACME Order pending and a Challenge that never validates
description: CertManagerCertNotReady fires because an ACME Order stays pending and its HTTP-01 or DNS-01 Challenge never validates (self check failing, solver path blocked, DNS record missing, rate limit hit), so no Secret is issued and the Ingress serves a default or old certificate.
tags: [certificates, cert-manager, acme, letsencrypt, order, challenge, certificaterequest, issuer, clusterissuer, http01, dns01, self-check, solver, ingress, tls, cmctl, CertManagerCertNotReady, CertManagerHittingRateLimits, CertManagerAbsent]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

`CertManagerCertNotReady` (community cert-manager mixin) fires and the `Certificate` shows
`READY=False`. Clients get a TLS warning or the wrong certificate because the Ingress falls back
to a default one, and the target Secret is missing or still holds the previous certificate.

The object chain is `Certificate → CertificateRequest → Order → Challenge`. **The useful error
is on the deepest object that exists**, not on the Certificate.

# Investigate

1. **Walk the chain down.** `list_resources` for `CertificateRequest`, `Order` and `Challenge`
   in the namespace, then `resource_spec` and `kube_events` (object = each) on the deepest one.
   By hand, `kubectl -n <ns> describe certificate|certificaterequest|order|challenge`. Its
   status message is the diagnosis.
2. **No Order at all** means the failure is before ACME: a missing or misnamed `issuerRef`, a
   namespaced `Issuer` referenced as a `ClusterIssuer`, or an issuer that is itself not Ready
   (`resource_spec` on the ClusterIssuer).
3. **HTTP-01.** cert-manager runs a solver pod (`cm-acme-http-solver-*`) behind a temporary
   Ingress at `/.well-known/acme-challenge/<token>`, then self-checks that URL from inside the
   cluster before asking the CA to validate. A Challenge reason starting
   `Waiting for HTTP-01 challenge propagation: failed to perform self check` is the
   in-cluster check failing; check `pod_status` for the solver, and the path from inside
   (hairpin to the public address) and from the internet.
4. **DNS-01.** The `_acme-challenge.<domain>` TXT record must exist in the authoritative
   zone, and the solver's credentials must be allowed to write it.
   `Waiting for DNS-01 challenge propagation` for minutes is normal; for hours it is not.
5. **Read the controller.** `pod_status` in the cert-manager namespace; `pod_logs` there if
   it is in `investigation.pod_log_namespaces`. The controller logs the ACME server's reply
   verbatim, including rate-limit and CAA errors.
6. **Check the rate limit.** `CertManagerHittingRateLimits`. A loop that recreates Orders
   exhausts the CA's issuance limits, after which nothing succeeds for that domain for a long
   window whatever you fix.

# Common causes

- **Public DNS for the name does not point at the ingress**, or does not exist yet.
- **The challenge path is intercepted**: an HTTPS redirect, IP allow-list or auth annotation
  on the Ingress, or a NetworkPolicy blocking the solver pod (`network_drops`).
- **The self check cannot reach the public address from inside** (no hairpin NAT, split DNS).
- **Wrong `issuerRef`**: no Order is created at all.
- **DNS-01 credentials** without write access to the zone, or the wrong zone configured.
- **CA rate limits** exhausted by repeated failed attempts.
- **A CAA record** forbidding the chosen CA.

# Resolution

- **Fix what the deepest object reported**: publish the DNS record, exempt the challenge path
  from redirect and auth, correct the `issuerRef`, grant the DNS credentials.
- **Iterate against the CA's staging endpoint**, whose rate limits are far looser.
- **Trigger a fresh attempt after the fix:** `cmctl renew <name> -n <ns>`. Otherwise a failed
  issuance waits out cert-manager's backoff (1 to 32 hours by default). Retrying before the fix
  only spends rate limit.
- **If rate-limited, stop retrying** and wait out the window; more attempts extend it.

# Not covered

- **Issued certificates nearing expiry** (`CertManagerCertExpirySoon` on a Ready
  certificate): the expiring-soon playbook.
- **cert-manager itself down** (`CertManagerAbsent`).
- **Non-ACME issuers** (Vault, Venafi, CA, SelfSigned), which have no Order or Challenge.
- **DNS zone and registrar administration.**
- **How a given ingress controller picks its default certificate.**
- Choosing between HTTP-01 and DNS-01, and wildcard requirements.
