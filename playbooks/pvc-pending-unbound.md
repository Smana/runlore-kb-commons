---
type: Playbook
title: PersistentVolumeClaim stuck Pending and never bound, pod has unbound immediate PersistentVolumeClaims
description: A PVC stays Pending (ExternalProvisioning, ProvisioningFailed, storageclass not found) so its pod stays Pending with FailedScheduling "pod has unbound immediate PersistentVolumeClaims" and KubePodNotReady fires, because the StorageClass is missing, the CSI provisioner is down or denied, the access mode is unsupported, or quota or topology cannot be met.
tags: [storage, pvc, persistentvolumeclaim, pending, unbound, storageclass, default-storageclass, provisioner, csi, ExternalProvisioning, ProvisioningFailed, WaitForFirstConsumer, accessModes, ReadWriteMany, resourcequota, KubePodNotReady, KubeStatefulSetReplicasMismatch, FailedScheduling]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

The PVC shows `STATUS Pending` with no volume. Its pod is `Pending` with `FailedScheduling`
`pod has unbound immediate PersistentVolumeClaims`, and `KubePodNotReady` or
`KubeStatefulSetReplicasMismatch` fire. `KubePersistentVolumeErrors` does not: it reads
PersistentVolume phases, and a claim that never bound has none.

**Rule out the benign case first.** With `volumeBindingMode: WaitForFirstConsumer` a PVC
stays Pending, with event `WaitForFirstConsumer` (`waiting for first consumer to be created
before binding`), until a pod using it is scheduled. A Pending PVC with no pod using it is
normal.

# Investigate

1. **Read the PVC's events.** `kube_events` (object = the PVC):
   - `ProvisioningFailed` carries the provisioner's error (class not found, quota, zone,
     permission).
   - `ExternalProvisioning` repeating (`Waiting for a volume to be created either by the
     external provisioner ...`) with nothing after it means the provisioner never answered.
2. **Read the claim and its class.** `resource_spec` on the PVC: `storageClassName`,
   `accessModes`, size, `selector`. Then on the StorageClass: does it exist, which
   `provisioner`, which `volumeBindingMode`? A PVC naming no class waits for a default class
   (`storageclass.kubernetes.io/is-default-class: "true"`) and is assigned one retroactively
   once it exists.
3. **Is the CSI controller alive?** `pod_status` for the driver's controller pods; `pod_logs` if
   its namespace is in `investigation.pod_log_namespaces`. A dead provisioner leaves every new
   PVC Pending with only `ExternalProvisioning` events.
4. **Did the cloud refuse?** `cloud_what_changed` with `failed_only=true` shows rejected
   volume-create calls (permission, quota, invalid zone or type).
5. **For static provisioning**, `list_resources` for PersistentVolumes and compare class, size,
   access modes and `claimRef`. A `Released` PV is not reusable until reclaimed.
6. **Check namespace quota.** `resource_spec` on the ResourceQuota: `requests.storage` or
   `persistentvolumeclaims` caps.

# Common causes

- **The named StorageClass does not exist**, or no default class exists for a class-less PVC.
- **The CSI driver is not installed, not running, or lacks cloud permission** to create volumes.
- **An access mode the provisioner does not offer**: `ReadWriteMany` on a block driver is the
  classic.
- **Cloud quota or zone capacity** exhausted for that volume type.
- **Topology mismatch** between a zonal class and where the pod can run.
- **No matching static PV**, or the candidate is `Released`.
- **A ResourceQuota** cap on storage or claim count.

# Resolution

- **Name an existing StorageClass or set a default**, in Git, so the fix survives reconcile.
- **Restore the CSI provisioner** or its cloud credentials; every new PVC is affected, so this
  is a platform incident.
- **Use a class that supports the access mode**, or change the mode.
- **Raise the quota**, or provision in a zone or type with capacity.
- **Class, access modes and a smaller size are immutable** on a PVC. Changing them means
  recreating the claim, which for a StatefulSet means deleting the claim it generated; a
  never-bound claim holds no data, but confirm it never bound first.

# Not covered

- **Bound PVCs filling up**: the PV filling playbook.
- **Volume node affinity conflicts** on a bound PVC: its own playbook.
- **Mount and attach failures** after binding (`FailedMount`, `FailedAttachVolume`,
  `Multi-Attach error`).
- **Volume expansion** of an existing PVC.
- Backup, snapshots, and cloud volume type selection.
