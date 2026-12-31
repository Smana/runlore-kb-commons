---
type: Playbook
title: Node DiskPressure evicting pods with "low on resource ephemeral-storage" and tainting the node
description: A node reports DiskPressure, so the kubelet evicts pods (The node was low on resource ephemeral-storage or inodes), garbage-collects images and taints the node disk-pressure:NoSchedule; KubeNodePressure, KubeNodeEviction or NodeFilesystemAlmostOutOfSpace fire and new pods cannot start there.
tags: [node, disk, DiskPressure, eviction, Evicted, EvictionThresholdMet, ephemeral-storage, emptyDir, image-gc, ImageGCFailed, FreeDiskSpaceFailed, containerd, inodes, logs, disk-pressure-taint, KubeNodePressure, KubeNodeEviction, NodeFilesystemAlmostOutOfSpace, NodeFilesystemSpaceFillingUp, NodeFilesystemFilesFillingUp, NodeFilesystemAlmostOutOfFiles, KubePodNotReady]
timestamp: "2026-08-02"
status: active
last_validated: "2026-12-31"
---

# Symptom

The node reports `DiskPressure=True` and the kubelet records `EvictionThresholdMet`
(`Attempting to reclaim ephemeral-storage`). Pods on it are `Evicted` with
`The node was low on resource: ephemeral-storage` (or `inodes`), and the node is tainted
`node.kubernetes.io/disk-pressure:NoSchedule`. `KubeNodePressure` and `KubeNodeEviction`
(kubernetes-mixin) fire, and node-exporter's `NodeFilesystemAlmostOutOfSpace` or, for inodes,
`NodeFilesystemAlmostOutOfFiles`.

Side effects that look unrelated: image pulls fail on that node only, and image garbage
collection makes pods that started instantly pull every time. A completely full disk can stop
the runtime and take the node `NotReady`. **Inode exhaustion is the variant people miss**:
`df -h` shows free space while every write fails.

Default hard thresholds: `nodefs.available<10%`, `imagefs.available<15%`,
`nodefs.inodesFree<5%`.

# Investigate

1. **Confirm the signal.** `resource_spec` on the Node (conditions, taints) and `kube_events`
   (object = the node): `EvictionThresholdMet`, `FreeDiskSpaceFailed`, `ImageGCFailed`.
   `pod_status` on evicted pods shows which resource triggered it.
2. **Find the filesystem.** `query_metrics` on
   `node_filesystem_avail_bytes / node_filesystem_size_bytes` and
   `node_filesystem_files_free / node_filesystem_files` for the node, by `mountpoint`. The
   runtime root and `/var/log` are the usual ones and are often separate filesystems.
3. **Rank ephemeral-storage consumers.** `kubectl top` does not show ephemeral storage and
   `kubelet_volume_stats_*` covers PVCs only. By hand, the kubelet summary API:
   `kubectl get --raw "/api/v1/nodes/<node>/proxy/stats/summary" | jq '.pods[] | {pod: .podRef.name, bytes: ."ephemeral-storage".usedBytes}'`.
4. **Check declared limits.** `resource_spec` on the top consumers: almost none set
   `ephemeral-storage` requests or limits, so one pod can fill a node unseen by the scheduler.
5. **One node or the pool?** `query_metrics` across nodes. Pool-wide means undersized disks
   or systemic growth, not one bad pod.
6. **Name the change.** `what_changed` on the top consumer: a new log level, a cache, a
   scratch directory.

# Common causes

- **High-volume stdout logging** with no rotation limit filling `/var/log/pods`.
- **An `emptyDir` used as scratch** with no `sizeLimit`.
- **Image accumulation** that GC thresholds never caught in time.
- **Writes to the container filesystem** instead of a volume.
- **Millions of small files** in a cache or spool directory (inodes).
- **A root disk sized for the base image**, not the workload's real ephemeral usage.

# Resolution

- **Reclaim space first**: prune unused images on the node, clear rotated logs, remove
  completed and failed pods still holding storage. Reclaimed space is gone for good, so leave
  anything a pod still uses.
- **Cordon the node** while working on it.
- **Fix the producer:** cap log volume, set `sizeLimit` on the `emptyDir`, move scratch data to
  a PVC.
- **Declare `ephemeral-storage` requests and limits** on workloads with real scratch usage, so
  the scheduler and kubelet act before pressure.
- **Set log rotation** (`containerLogMaxSize`, `containerLogMaxFiles`) and image GC thresholds
  in the node configuration so every node inherits them.
- **Grow the node disk** if usage is legitimate and pool-wide.

# Not covered

- **PersistentVolume capacity** (`KubePersistentVolumeFillingUp`): the PV playbook.
- **A pod evicted for exceeding its own `ephemeral-storage` limit** without node pressure: the
  message names the container and its limit; raise the limit or fix the writer.
- **Memory pressure eviction**: same mechanism, different resource and playbook.
- **NotReady for reasons other than disk.**
- Node image and disk sizing for a managed node pool, and log pipeline design.
