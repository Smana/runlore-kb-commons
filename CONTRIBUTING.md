# Contributing

This bundle has a narrower remit than a normal knowledge base, and the constraints below are
what keep it safe to load into someone else's cluster sight-unseen. An entry that would be
excellent in *your* catalog can still be wrong here.

## The one rule that decides everything

**An entry belongs here only if it is true for a platform you have never seen.**

Everything below follows from that. If you find yourself writing a namespace name, a Helm
release name, a cloud account, an internal hostname, or "we set this to 4 because of the
2024 incident" — that is excellent knowledge, and it belongs in *your own* catalog, where it
can also fire instant recall. It does not belong here.

## The OKF field contract

```yaml
---
type: Playbook                  # required — and always Playbook here (see below)
title: <one line, the failure in its condition, event or alert words>   # required, at most 120 bytes
description: <1-3 sentences: symptom, what fires, what stalls>   # required
tags: [<alert names>, <components>, <keywords>]
timestamp: "YYYY-MM-DD"
status: active
last_validated: "YYYY-MM-DD"    # when a human last confirmed this is still true
---
```

- **`type` must be `Playbook`.** `Incident` requires a `resource:` — it records what happened
  to one concrete workload. Nothing here is anchored to a workload, so nothing here is an
  Incident. CI enforces this.
- **Never set `resource`.** This is the load-bearing constraint. A `resource` claims a
  namespace and workload that exist in *your* cluster and not in the reader's. It is also
  what would let the entry fire instant recall — answering an incident without looking at it,
  from a generic playbook. CI enforces this too.
- **`tags` are how the entry gets found.** Include the alert names that lead an operator here
  (`KubePodCrashLooping`, `HelmReleaseNotReady`), the components involved, and the words
  someone would actually search. Where an alert name is a community convention rather than an
  upstream mixin rule, say so in the entry instead of implying a standard.
- **Write the title and description in the words an alert or event carries**
  (`ProgressDeadlineExceeded`, `failed calling webhook`, `toomanyrequests`). Recall is BM25
  over title, description, tags and body with no stemming, so `CrashLoopBackOff` and
  `crash looping` are different tokens.
- **Quote, or avoid, a colon followed by a space** in `title` and `description`. Plain YAML
  scalars cannot contain one; `validate-kb` rejects the file, `check-entries.py` does not.
- **`last_validated` is a promise.** It means a human confirmed the entry still matches
  current behaviour — not that the file was edited. Do not bump it on a typo fix.

## Body structure

```markdown
# Symptom
What the operator sees, including what alert fires and what stalls. Name the exact
status/condition strings — they are what someone greps for.

# Investigate
Numbered, ordered steps. Each step should either narrow the cause or rule something out.
Say WHY a step comes where it does when the ordering is load-bearing. Name the RunLore tool
that takes the reading, then the kubectl equivalent (see below).

# Common causes
The realistic ones, roughly by frequency. Not an exhaustive taxonomy.

# Resolution
The reversible move first, then the fix. Say plainly when a mitigation is not a fix.

# Not covered
Required. See below.
```

### `# Not covered` is required, and it is not decoration

A generic playbook is most dangerous at its edges — where it looks applicable and is not.
Every entry must name the adjacent failure classes it does **not** explain: the OOM playbook
says it does not cover node memory pressure; the scheduling playbook says it does not cover
volume node affinity conflicts.

Write it as the boundary you would want stated if you were reading this at 3am with the wrong
mental model.

## Name RunLore's investigation tools

An investigation reads these entries through `kb_search`, which returns the top three hits
with their full body. A step that names the tool to call is one the loop can act on; a step
that only shows `kubectl` has to be translated first. Name the tool and its key arguments in
backticks, then give the `kubectl` command for a human. Keep entries near 500 to 800 words:
three long hits crowd out the evidence.

| Tool | Reads |
|---|---|
| `pod_status` | Pod phase, container states, exit codes, restarts, node |
| `kube_events` | Events for a namespace or one object |
| `pod_logs` | Container logs, `previous=true` for the last crash; init containers first while a pod is initializing |
| `controller_logs` | Flux controllers only (source, kustomize, helm, notification) |
| `resource_spec` | Any object's spec and status, CRDs included; shows `spec.suspend`, `crossplane.io/paused` and replicas first |
| `list_resources` | Names of every object of a kind in a namespace; an empty list is evidence |
| `workload_ownership` | Owner chain, GitOps owner and live drift |
| `gitops_resource_status`, `gitops_tree` | Flux objects and Argo CD Applications, and what they manage |
| `what_changed`, `source_diff` | Recent GitOps revisions and rollouts, and the code diff behind a version bump |
| `incident_timeline` | Alerts, events and changes merged in time order |
| `query_metrics`, `query_metrics_range`, `discover_metrics` | PromQL |
| `query_logs`, `logs_error_summary`, `discover_log_fields` | The log backend |
| `network_drops` | NetworkPolicy denials and flow-log drops |
| `cloud_what_changed` | Cloud audit-log calls on a named resource; `failed_only=true` for rejected ones |
| `cloud_resource_health` | Node group health, scaling activities, instance status checks |
| `alert_rule` | The rule behind an alert |

Two limits to write around. `resource_spec` and `list_resources` refuse Secrets, so anything
that needs a Secret's content is a by-hand step. `pod_logs` reads only the incident's namespace
and the namespaces the operator allows in `investigation.pod_log_namespaces`; say so when the
logs that matter live in a controller's namespace.

## What a good entry does

- **Names the reading that distinguishes causes.** "Read the `FailedScheduling` tally — the
  counts tell you whether this is capacity, policy, or placement" beats "check the events".
- **Prefers the reversible action first.** Roll back, then diagnose. `validate-kb` warns
  when a block calls an action reversible and also mentions deleting, pruning or forcing, so
  say what an action loses instead of calling it safe.
- **Says when the obvious fix is not a fix.** Raising a memory limit is a mitigation for
  genuinely-higher usage and a delay tactic for a leak. Say which.
- **Points at the neighbouring entry** rather than half-explaining it.
- **Verifies commands exist.** Do not prescribe a command you have not run. (A previous entry
  in RunLore's own seed bundle told operators to run `flux rollback`, which is not a verb the
  flux CLI has — an `unknown command` at the worst possible moment.)

## What gets rejected

- Anything cluster-, org-, or vendor-specific (see the one rule above).
- A `resource:` field, or `type: Incident`.
- A missing `# Not covered` section.
- Entries that restate `kubectl describe` output without saying what to conclude from it.
- Near-duplicates of an existing entry. Extend the existing one instead — two overlapping
  playbooks compete in ranking and neither wins cleanly.

## Validation

CI runs two checks on every PR: RunLore's own validator, and the commons constraints it has
no opinion about (resource-less, `Playbook` only, `# Not covered` present):

```bash
go run github.com/Smana/runlore/cmd/lore@latest validate-kb playbooks
python3 hack/check-entries.py playbooks
```

`validate-kb` must exit 0 with no output. Run both locally before opening a PR, and run
`validate-kb` with the RunLore version you deploy as well (`@vX.Y.Z` instead of `@latest`).

## Commits

Conventional Commits, lower case: `fix:` for a wrong fact, `feat:` for a new entry,
`refactor:` for a rewrite that keeps the meaning, `docs:` for this file, the README and the
index. Keep `index.md` in step with `playbooks/` in the same PR.

## Writing entries with help

RunLore ships **[kb-steward](https://smana.github.io/runlore/docs/reference/kb-steward/)**, a
Claude Code skill that interviews you and turns what you know into OKF entries. It applies
directly here — just hold it to this file's constraints, which are stricter than its default
(resource-less, `Playbook` only, `# Not covered` required).

## License

Contributions are Apache-2.0, matching the repository.
