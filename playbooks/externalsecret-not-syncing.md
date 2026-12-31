---
type: Playbook
title: ExternalSecret Ready=False with SecretSyncedError, or SecretStore not Valid, so the Secret stops syncing
description: An External Secrets Operator ExternalSecret reports Ready=False with reason SecretSyncedError (could not get secret data from provider), or its SecretStore or ClusterSecretStore is not Ready (InvalidProviderConfig, ValidationFailed), so the Kubernetes Secret is missing, stale or partial and consuming pods fail with CreateContainerConfigError or old credentials.
tags: [external-secrets, externalsecret, secretstore, clustersecretstore, eso, secrets, sync, SecretSyncedError, SecretSynced, SecretDeleted, InvalidProviderConfig, InvalidStoreConfiguration, ValidationFailed, refreshInterval, force-sync, creationPolicy, deletionPolicy, vault, secrets-manager, parameter-store, CreateContainerConfigError, externalsecret_sync_calls_error]
timestamp: "2026-12-31"
status: active
last_validated: "2026-12-31"
---

# Symptom

`kubectl get externalsecret -A` shows `READY=False` and `STATUS SecretSyncedError`, or the
store shows `READY=False`. Consumers see the effect: a missing Secret or key
(`CreateContainerConfigError`), or an old value after a rotation (authentication failures
against a database or API). ESO ships no alert rules; platforms alert on
`externalsecret_status_condition{condition="Ready",status="False"}` or on
`externalsecret_sync_calls_error`.

The object chain is `ExternalSecret → SecretStore or ClusterSecretStore → provider`. One broken
store fails every ExternalSecret that uses it; one broken ExternalSecret beside healthy
siblings points at that remote key or its permissions.

# Investigate

1. **Read the ExternalSecret's condition.** `resource_spec` on the ExternalSecret
   (`external-secrets.io/v1`): `Ready` reason and message, `refreshInterval`,
   `.status.refreshTime`, `secretStoreRef`, the remote keys under `data` or `dataFrom`,
   `target.creationPolicy` and `target.deletionPolicy`. `kube_events` on it carries the
   provider error (`UpdateFailed` and similar).
2. **Read the store.** `resource_spec` on the referenced SecretStore or ClusterSecretStore:
   `Ready` with reason `Valid`, or `InvalidProviderConfig`, `InvalidStoreConfiguration`,
   `ValidationFailed`. A ClusterSecretStore's `spec.conditions` can restrict which namespaces
   may use it.
3. **How wide is it?** `query_metrics` on
   `externalsecret_status_condition{condition="Ready",status="False"}` by namespace and store.
   All ExternalSecrets of one store failing means the store's credentials; one failing means its
   key.
4. **Classify the provider error.**
   - **access denied**: the store's identity (workload identity, static credentials) lost a
     permission, or the key moved outside its allowed path.
   - **not found**: the remote key or property was renamed or deleted.
   - **throttling**: too many ExternalSecrets with short `refreshInterval` against one account.
   - **authentication to the provider itself** failing: the store's credentials expired.
5. **See it from the cloud side.** `cloud_what_changed` with `failed_only=true` on the remote
   secret name lists denied reads; without `failed_only`, a rotation or deletion of the key.
6. **Read the controller.** `pod_status` for the ESO pods; `pod_logs` if their namespace is in
   `investigation.pod_log_namespaces`. RunLore cannot read the target Secret itself; by hand,
   `kubectl -n <ns> describe secret <name>` lists keys without values.

# Common causes

- **The store's identity lost access**: a role binding renamed, a policy narrowed, static
  credentials rotated on the provider side only.
- **The remote key or one property renamed or deleted**, often in a reorganisation.
- **A templated key** (`dataFrom.extract`, `template`) that no longer matches the remote JSON.
- **Throttling** from many ExternalSecrets refreshing too often.
- **`refreshInterval: 0`**, which syncs once and never again, so a rotated value never arrives.
- **The ESO controller down**, so nothing refreshes and statuses go stale.

# Resolution

- **Fix the store's access or the remote key**, then force a sync rather than waiting for the
  interval: `kubectl -n <ns> annotate externalsecret <name> force-sync=$(date +%s) --overwrite`.
- **Confirm the result**, not just `Ready`: the Secret's keys exist and consumers that read the
  value only at startup are restarted.
- **Know the policies before deleting anything.** With `creationPolicy: Owner` (the default)
  the target Secret is owned by the ExternalSecret, so deleting the ExternalSecret deletes the
  Secret and every pod that mounts it fails at its next start. With `deletionPolicy: Delete`, a
  remote key deleted on the provider removes the Secret too.
- **Raise `refreshInterval`** where throttling is the cause.

# Not covered

- **The pod-side symptom**: the `CreateContainerConfigError` playbook.
- **Secrets Store CSI driver** and other secret integrations.
- **Provider-side secret design**, rotation schedules and IAM policy authoring.
- **PushSecret** (writing Kubernetes Secrets out to a provider).
- Generators (ECR tokens, passwords) beyond recognising that they fail the same way.
