---
type: Playbook
title: Gateway API HTTPRoute or Ingress returning 5xx or no backends (Accepted=False, ResolvedRefs=False, 503)
description: Traffic through a Gateway API Gateway and HTTPRoute, or an Ingress, returns 500, 502, 503 or 504 or never reaches the app, because the route is not Accepted (NotAllowedByListeners, NoMatchingListenerHostname), its backendRef does not resolve (BackendNotFound, RefNotPermitted without a ReferenceGrant), the backend Service has no ready endpoints, or the Gateway is not Programmed.
tags: [gateway-api, gateway, httproute, grpcroute, ingress, ingress-controller, 5xx, 500, 502, 503, 504, no-healthy-upstream, Accepted, ResolvedRefs, Programmed, NotAllowedByListeners, NoMatchingListenerHostname, NoMatchingParent, BackendNotFound, RefNotPermitted, ReferenceGrant, ListenersNotValid, AddressNotAssigned, Conflicted, envoy, TargetDown]
timestamp: "2026-12-31"
status: active
last_validated: "2026-12-31"
---

# Symptom

Clients get 5xx, or 404 for a host that should exist, from a gateway or ingress controller while
the app's pods look healthy. Read the status code first:

- **503** (`no healthy upstream` on Envoy-based gateways): the backend Service has no ready
  endpoints. The Gateway API spec says implementations SHOULD return 503 here.
- **500**: a Gateway API `backendRef` that does not resolve. The spec requires 500 for requests
  routed to an invalid backend, in proportion to that backend's weight.
- **502**: the backend accepted and then reset or closed the connection.
- **504**: the backend did not answer within the route or proxy timeout.
- **404**: no route matched the host or path, often a route that was never `Accepted`.

# Investigate

1. **Read the route's status per parent.** `resource_spec` on the `HTTPRoute` (or `GRPCRoute`):
   `.status.parents[].conditions`.
   - `Accepted=False`: `NotAllowedByListeners` (the listener's `allowedRoutes` excludes the
     route's namespace or kind), `NoMatchingListenerHostname`, `NoMatchingParent` (wrong
     `sectionName` or port), `UnsupportedValue`.
   - `ResolvedRefs=False`: `BackendNotFound`, `RefNotPermitted` (a cross-namespace backend with
     no `ReferenceGrant` in the backend's namespace), `InvalidKind`, `UnsupportedProtocol`.
2. **Read the Gateway.** `resource_spec` on the `Gateway`: `Accepted` and `Programmed` (reasons
   `Invalid`, `AddressNotAssigned`, `NoResources`), and per listener `Conflicted`
   (`HostnameConflict`, `ProtocolConflict`), `ResolvedRefs` (a TLS certificate Secret missing or
   not permitted) and `Programmed`.
3. **Check the backend.** `resource_spec` on the Service and `list_resources` for its
   EndpointSlices: no ready endpoints is the no-endpoints playbook. Check the `backendRef` port
   is the Service port, not the container port.
4. **For an Ingress**, `resource_spec` shows `ingressClassName`, rules and TLS; `kube_events` on
   it carry the controller's sync errors; an Ingress whose class no controller watches is
   silently ignored.
5. **Read the controller.** `pod_status` for the gateway or ingress controller and its data
   plane; `pod_logs` if its namespace is in `investigation.pod_log_namespaces`.
   `query_metrics` on the proxy's request metrics by status and upstream separates one route
   from all routes.
6. **Is traffic reaching the backend at all?** `network_drops` between the proxy's namespace and
   the backend's: a default-deny policy in the backend namespace without an allow from the
   gateway returns 503 or 504.
7. **Name the change.** `what_changed` on the route, the Gateway and the backend workload.

# Common causes

- **Backend pods not Ready** or scaled to zero (503).
- **A cross-namespace `backendRef` without a `ReferenceGrant`** (500, `RefNotPermitted`).
- **A route attached to a listener that does not allow it**: namespace not selected by
  `allowedRoutes`, hostname not matching the listener.
- **A wrong `backendRef` port** or Service name after a rename (`BackendNotFound`).
- **The Gateway not Programmed**: no address from the load balancer, invalid parameters, a TLS
  Secret missing.
- **A NetworkPolicy in the backend namespace** blocking the proxy.
- **Timeouts shorter than the backend's slowest response** (504).

# Resolution

- **Fix what the condition names**, in Git: the `allowedRoutes`, hostname or `sectionName`; the
  `backendRef` name and port; a `ReferenceGrant` in the backend's namespace scoped to that route's
  namespace and kind.
- **For 503**, fix the backend pods; the route is fine.
- **For a NetworkPolicy block**, allow ingress from the gateway's data-plane pods on the backend
  port.
- **For a Gateway not Programmed**, read the implementation's own resources (its load balancer
  Service, its infrastructure parameters) for the missing address or capacity.

# Not covered

- **Cloud load balancer target health** in front of the gateway: the AWS load balancer target
  playbook.
- **Implementation-specific policies** (rate limits, auth filters, retries) and their CRDs.
- **TLS certificate issuance**: the cert-manager playbooks.
- **Service mesh routing** inside the cluster.
- Choosing a Gateway API implementation, or migrating from Ingress.
