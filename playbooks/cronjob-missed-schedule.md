---
type: Playbook
title: CronJob not starting Jobs, missed schedules, TooManyMissedTimes or JobAlreadyActive
description: A CronJob stops creating Jobs on schedule because it is suspended, its concurrencyPolicy Forbid keeps skipping runs behind a hung Job (JobAlreadyActive), startingDeadlineSeconds expired (MissSchedule), more than 100 start times were missed (TooManyMissedTimes), or its schedule or timeZone is invalid; the work silently stops happening.
tags: [cronjob, job, batch, schedule, missed-schedule, MissSchedule, TooManyMissedTimes, JobAlreadyActive, UnparseableSchedule, InvalidSchedule, UnknownTimeZone, startingDeadlineSeconds, concurrencyPolicy, Forbid, suspend, timeZone, lastScheduleTime, kube_cronjob_status_last_schedule_time, KubeJobNotCompleted]
timestamp: "2026-12-31"
status: active
last_validated: "2026-12-31"
---

# Symptom

The work a CronJob does (a backup, a report, a cleanup) has not happened, and nothing alerted
because nothing failed: no Job was created. kubernetes-mixin has no missed-schedule rule;
platforms alert on `time() - kube_cronjob_status_last_schedule_time` or
`kube_cronjob_status_last_successful_time`. The CronJob's events say why:

- `JobAlreadyActive`, `Not starting job because prior execution is running and concurrency
  policy is Forbid`: a previous Job is still running (often hung).
- `MissSchedule`, `Missed scheduled time to start a job`: the controller noticed the run later
  than `startingDeadlineSeconds` allows.
- `TooManyMissedTimes`, `too many missed start times. Set or decrease
  .spec.startingDeadlineSeconds or check clock skew`: more than 100 runs were missed, and the
  controller stops trying for that window.
- `UnparseableSchedule`, `InvalidSchedule`, `UnknownTimeZone`: the spec itself is wrong.

# Investigate

1. **Read the spec and status.** `resource_spec` on the CronJob shows `.spec.suspend` first,
   then `schedule`, `timeZone`, `concurrencyPolicy`, `startingDeadlineSeconds`,
   `.status.lastScheduleTime`, `.status.lastSuccessfulTime` and `.status.active`.
2. **Read its events.** `kube_events` (object = the CronJob) for the reasons above.
3. **Is a previous Job still active?** `.status.active` lists it; `resource_spec` and
   `pod_status` on that Job. Under `Forbid`, a Job hung on a dependency or Pending for capacity
   blocks every later run.
4. **Was it suspended?** `suspend: true` means runs during the suspension are missed; on
   resume, the controller starts the most recent missed run, subject to
   `startingDeadlineSeconds`. `what_changed` on the CronJob's owner shows who set it.
5. **Check the arithmetic.** A `startingDeadlineSeconds` under 10 seconds may never schedule,
   because the controller checks every 10 seconds. Without it, a controller outage longer than
   100 intervals ends in `TooManyMissedTimes`.
6. **Check the schedule's time zone.** `CRON_TZ=` or `TZ=` in `schedule` is rejected; use
   `spec.timeZone`. Without it the schedule runs in the controller manager's time zone, so a run
   at "02:00" may be hours off.
7. **If Jobs are created and fail**, it is the Job-failed playbook.

# Common causes

- **A hung previous Job under `concurrencyPolicy: Forbid`.**
- **Suspended for maintenance** and never resumed.
- **`startingDeadlineSeconds` too short**, so a short controller delay skips the run.
- **A long control-plane or controller outage**, ending in `TooManyMissedTimes`.
- **A schedule or time-zone mistake**: the job runs, just not when expected.
- **History limits at 0**, so Jobs ran but left no trace and looked missed.

# Resolution

- **Unblock a hung Job:** find why it hangs (Job-failed and pod playbooks), then delete it so the
  next run can start; give the Job an `activeDeadlineSeconds` so it cannot hang forever.
- **Resume a suspended CronJob** in Git once you know who suspended it.
- **Set `startingDeadlineSeconds`** to a value well above 10 seconds and below the interval, so
  missed runs are skipped cleanly instead of accumulating.
- **Run the missed work now** if it matters:
  `kubectl create job <name>-manual --from=cronjob/<cronjob>`, after checking that a late or
  duplicate run is safe.
- **Fix the schedule or set `spec.timeZone`** in Git.

# Not covered

- **Jobs that start and fail**: the Job-failed playbook.
- **Scheduling backlogs in external schedulers** (Argo Workflows CronWorkflows, Airflow).
- **Clock skew on control-plane hosts**, beyond recognising the `TooManyMissedTimes` hint.
- Whether a missed backup or report needs a catch-up run.
