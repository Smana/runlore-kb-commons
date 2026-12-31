# RunLore Knowledge Commons

A shared, vendor-neutral catalog of **generic** SRE playbooks in [OKF](https://github.com/GoogleCloudPlatform/knowledge-catalog)
format, covering failure *classes* every Kubernetes platform hits: GitOps reconciliation
failures, workload crash, OOM, probe, rollout and batch problems, autoscaling, storage,
networking, certificates and secrets, node health, the API server and admission, the
infrastructure control planes that provision what workloads depend on, a few EKS-specific
failures, and attributing a failure to the change that caused it.

It exists so a fresh [RunLore](https://github.com/Smana/runlore) deployment has something to
ground an investigation on **before** you have curated a single entry of your own.

## Using it

Point a RunLore deployment at it as a second, read-only catalog root:

```yaml
catalog:
  dir: /var/lib/runlore/catalog          # your own catalog — curated from your incidents
  commons:
    url: https://github.com/Smana/runlore-kb-commons
    branch: main                         # or ref: <tag or full commit SHA>, not both
    interval: 24h
    dir: /var/lib/runlore/commons        # MUST differ from catalog.dir
```

Track `branch: main` to get fixes as they merge, or pin `ref:` to a release tag and move it
deliberately.

Both roots are indexed together, so `kb_search` searches one index. Your own entries win
scoring ties — this bundle is a floor, never competition. RunLore's curator never writes
here; drafted entries always land in your own catalog repo.

Full documentation: [Knowledge Commons](https://smana.github.io/runlore/docs/concepts/knowledge-commons/).

## What these entries are — and are not

Every entry is `type: Playbook` and carries **no `resource:` field**. That is deliberate, and
it has one consequence worth understanding before you rely on this bundle:

**These entries never fire instant recall.** RunLore's instant recall short-circuits the LLM
loop when the catalog already holds a trustworthy answer, but it applies a structural filter
first: an entry's `resource` must agree with the alert's workload. A resource-less entry can
only agree with a request that itself carries no workload, and real Kubernetes alerts carry a
namespace and a workload.

That is correct behaviour, not a limitation. Instant recall answers an incident *without
looking at it*. Doing that from a generic playbook would assert that your `CrashLoopBackOff`
has the textbook cause — exactly the confidently-wrong answer that makes cached knowledge
worse than none.

What these entries do is ground `kb_search`, which applies no structural filter. The model
finds and cites them mid-investigation, where they belong: telling the loop which command to
run next and which readings distinguish one cause from another. The evidence still gets
gathered; the playbook makes gathering it faster.

For instant recall you need entries scoped to your workloads (`resource: <namespace>/<name>`).
Those are the ones RunLore drafts from your own incidents.

## Scope discipline

Every entry ends with a `# Not covered` section naming the adjacent failure classes it does
**not** explain. A generic playbook is most dangerous at its edges, where it looks applicable
and is not — so each entry states its own boundary rather than leaving that to inference.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). In short: entries must be generic, resource-less,
vendor-neutral, and must state what they do not cover. CI runs `lore validate-kb` and
`hack/check-entries.py` on every PR.

## License

Apache-2.0. See [LICENSE](LICENSE).
