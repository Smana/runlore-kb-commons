---
type: Playbook
title: Kubernetes Job failed with BackoffLimitExceeded or DeadlineExceeded
description: A Job reports condition Failed with reason BackoffLimitExceeded (Job has reached the specified backoff limit), DeadlineExceeded (Job was active longer than specified deadline), PodFailurePolicy or FailedIndexes, and KubeJobFailed fires; its pods may already be gone, so the evidence has to be recovered before it is garbage-collected.
tags: [job, batch, BackoffLimitExceeded, DeadlineExceeded, PodFailurePolicy, FailedIndexes, backoffLimit, activeDeadlineSeconds, podFailurePolicy, ttlSecondsAfterFinished, restartPolicy, migration, hook, KubeJobFailed, KubeJobNotCompleted, kube_job_failed]
timestamp: "2026-12-31"
status: active
last_validated: "2026-12-31"
---

# Symptom

`KubeJobFailed` (kubernetes-mixin, over `kube_job_failed > 0`) fires. The Job's `Failed`
condition carries a reason:

- `BackoffLimitExceeded`, `Job has reached the specified backoff limit`: pods failed
  `backoffLimit` times (default 6), retried with backoff of 10s, 20s, 40s and so on, capped at
  10 minutes.
- `DeadlineExceeded`, `Job was active longer than specified deadline`: `activeDeadlineSeconds`
  ran out. It takes precedence over `backoffLimit`, and running pods are terminated.
- `PodFailurePolicy`: a `podFailurePolicy` rule with action `FailJob` matched an exit code or
  pod condition.
- `FailedIndexes` (Indexed Jobs with `backoffLimitPerIndex`): some indexes failed.

`KubeJobNotCompleted` is the other shape: the Job has run longer than expected without
finishing. A failed Job that was a Helm hook or a migration usually also breaks the release or
rollout that waited on it.

# Investigate

1. **Read the Job's conditions and spec.** `resource_spec` on the Job: the `Failed` reason and
   message, `backoffLimit`, `activeDeadlineSeconds`, `podFailurePolicy`, `restartPolicy`,
   `ttlSecondsAfterFinished`. `kube_events` on it shows each pod it created and the final
   failure.
2. **Find its pods before they vanish.** `pod_status` with the Job's selector
   (`batch.kubernetes.io/job-name=<job>`): exit code and reason per attempt. A
   `ttlSecondsAfterFinished` deletes the Job and its pods after finishing, and a CronJob's
   history limits delete old ones.
3. **Read the logs.** `pod_logs` on a failed pod (`previous=true` when `restartPolicy:
   OnFailure` restarted the container in place). If the pods are gone, `query_logs` for the
   Job's pod names in the log backend is the only remaining record.
4. **Classify the exit.** Exit code 1 or 2 is the program failing; `OOMKilled` is memory;
   `DeadlineExceeded` with pods still running means the work is slower than the deadline, not
   failing. Pods that never started (`ImagePullBackOff`, `CreateContainerConfigError`, Pending)
   count against nothing until they fail, so a Job can hang rather than fail.
5. **Name the change.** `what_changed` and `source_diff` on the Job's owner (CronJob, Helm
   release, GitOps object): a new image, arguments or a data change it now trips on.

# Common causes

- **The program fails deterministically** on its input: every retry fails the same way, and
  retries only delay the alert.
- **A dependency unreachable at start** (database, object store, API), so each attempt exits.
- **OOMKilled** batch work whose memory grows with the data.
- **`activeDeadlineSeconds` shorter than the work** after the data grew.
- **`restartPolicy: OnFailure`** restarting in place, so failures accumulate as container
  restarts on one pod and logs of earlier attempts are lost.
- **Missing credentials or config** for the job's identity.

# Resolution

- **Fix the cause, then re-run.** A failed Job does not retry once failed; re-create it (delete
  and re-apply, or for a CronJob `kubectl create job <name> --from=cronjob/<cronjob>`). Check
  first that the work is safe to repeat: a half-applied migration or a partial export may need
  cleaning up before it runs again.
- **Raise `activeDeadlineSeconds` or resources in Git** when the work legitimately grew.
- **Use `podFailurePolicy`** to fail fast on exit codes that retrying cannot fix, and to ignore
  disruptions (node drain, preemption) that should not count against `backoffLimit`.
- **Keep evidence:** set `ttlSecondsAfterFinished` long enough to investigate, or ship pod logs
  to a backend.

# Not covered

- **CronJobs that do not start at all**: the CronJob missed-schedule playbook.
- **Helm hook Jobs blocking a release**: the HelmRelease upgrade-failed playbook covers the
  release side.
- **Pods that never start**: the image-pull, config-error and unschedulable playbooks.
- **Batch frameworks and queues** (Argo Workflows, Kueue, Spark operators) with their own
  status.
- Making the job idempotent.
