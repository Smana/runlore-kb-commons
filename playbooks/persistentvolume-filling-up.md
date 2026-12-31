---
type: Playbook
title: PersistentVolume filling up, KubePersistentVolumeFillingUp predicting no space left on device
description: KubePersistentVolumeFillingUp or KubePersistentVolumeInodesFillingUp fires because a bound PVC is low on space or inodes, or projected to run out within days; writes then fail with no space left on device and the workload degrades or crash-loops.
tags: [storage, pvc, persistentvolume, disk, capacity, inodes, expansion, resize, no-space-left-on-device, FileSystemResizePending, allowVolumeExpansion, retention, KubePersistentVolumeFillingUp, KubePersistentVolumeInodesFillingUp, kubelet_volume_stats_available_bytes]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

`KubePersistentVolumeFillingUp` (kubernetes-mixin, over
`kubelet_volume_stats_available_bytes / kubelet_volume_stats_capacity_bytes`) fires in two
forms: critical at very low free space, and a warning that **predicts** exhaustion within days
from the trend, so it can fire while the volume still looks fine.
`KubePersistentVolumeInodesFillingUp` is the same for inodes: plenty of free bytes and no free
inodes fails writes just as hard, and `df -h` will not show it. The workload then logs
`no space left on device` and may crash-loop.

# Investigate

1. **Identify the claim and its consumer.** The alert carries `namespace` and
   `persistentvolumeclaim`; `resource_spec` on the PVC shows capacity, storage class and
   conditions, and `pod_status` the pod using it.
2. **Read bytes and inodes.** `query_metrics` on both ratios:
   `kubelet_volume_stats_available_bytes / kubelet_volume_stats_capacity_bytes` and
   `kubelet_volume_stats_inodes_free / kubelet_volume_stats_inodes`. Low inodes with healthy
   bytes means millions of small files.
3. **Read the growth curve.** `query_metrics_range` over days. Steady linear growth is data
   accumulating and needs capacity; a sudden knee is an event (log verbosity raised, retention
   disabled, a dump job, rotation stopped). `what_changed` on the workload around the knee.
4. **Confirm writes are failing.** `pod_logs` or `logs_error_summary` for
   `no space left on device`.
5. **Check expansion is possible.** `resource_spec` on the StorageClass:
   `allowVolumeExpansion`.
6. **By hand, find the consumer inside the pod:** `df -h <mount>`, `df -i <mount>` and
   `du -xh --max-depth=1 <mount> | sort -h`. `du` far below `df` means deleted files still held
   open.

# Common causes

- **Logs or traces written to the volume** with no rotation, or rotation that broke.
- **Retention or compaction disabled** in a database, metrics store or broker.
- **A backup or export job** writing to the data volume and never cleaning up.
- **Deleted-but-open files**: space returns only when the process restarts.
- **A volume sized for launch-day data** that the workload outgrew.
- **Millions of tiny files** in a cache or queue directory (inodes).

# Resolution

- **Reclaim space first**, confirming each item is disposable because removal is permanent:
  rotate old logs, trigger compaction, clear the cache directory, remove stale backups.
- **Restart the holder** when deleted-but-open files are the cause.
- **Expand the volume** when growth is legitimate: raise `spec.resources.requests.storage` in
  Git (needs `allowVolumeExpansion: true`). Expansion is **one-way**, and some cloud volumes
  accept only one modification every few hours, so expand once and generously.
- **Check the resize finished.** A `FileSystemResizePending` condition on the PVC means the
  file system grows only when a pod next mounts it; restart the pod if the driver needs it.
- **Fix retention in the same change**, or the alert returns at the new size.

# Not covered

- **Node ephemeral disk pressure**: the node's filesystem, not a PV; the disk pressure playbook.
- **PVCs that never bound**: the PVC pending playbook.
- **Shrinking a volume**, which Kubernetes does not support (create new, migrate, delete old).
- **Snapshots, backup and restore.**
- Retention values for any specific database or log pipeline.
