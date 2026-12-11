# Work verification on the current ZeroLeak stack

## Feasibility decision

The current attacker is a real Ollama client. It emits bounded attack-plan knobs;
`redteam/plan.py` compiles them into metadata events. The defender uses its existing
rules, employee IsolationForest models, and structured Ollama investigation/tuning.
The updated console streams the attacker's thinking and execution timeline.

Feature 1 is relevant to the fake-ticket and slow, small-read threats. The detector
can flag these after observing events, while a participating record service can
check work and reserve a shared allowance before returning a record. The new
prevention test lives in the existing **Attack test** page, including before a
training run starts. Staff codes, pseudonyms and customer links come from the same
synthetic bank generator. Trusted cases narrow each officer's loan portfolio to
five customers with three unique customer-record releases, plus an explicitly
assigned second reviewer. These grants are fictional bank-controlled fixtures,
not permissions inferred from attacker claims or learned from attack traffic.

The prior learned loan-stage model is omitted: this application's event contract
has no loan stages or document categories on which to train or evaluate it. No
replacement LLM, employee model or synthetic training loop is introduced.

Feature 2's document assistant, injection scanner and external-report approvals
are omitted. The current app does not ingest documents for an agent, expose report
email tools or give its defender LLM direct access to customer data. Its existing
structured-output schemas, whitelisted investigator actions and bounded,
false-positive-tested policy changes already address its actual LLM action
boundary. A standalone document assistant would introduce a new unrelated
workflow. No Granite Guardian integration or document-injection efficacy is
claimed here.

## What changes

Two participating demo read routes verify work, officer assignment, customer scope,
record type/version, active status and expiry. They reserve unique
`(customer_id, record_type, version)` items under one work-level lock before
returning any records. Identical rereads are logged but count once. Both officers,
both routes and all sessions share the limit. A mixed invalid batch or a batch
that exceeds the budget returns no records. Unknown tickets never create grants.
Closing work blocks further reads. Dismissing a hold alert only changes alert
status; it cannot erase release history or increase the allowance.

With no `DATABASE_URL`, a process-local lock protects state. PostgreSQL mode uses
a JSONB aggregate and `SELECT ... FOR UPDATE` to serialize the entire check and
reservation across API workers. A configured database failure does not fall back
to memory. The aggregate favors demo correctness over production throughput.
An incompatible older loan-demo registry is rejected rather than silently migrated
or reset; preserving its ledger requires an explicit migration.
SOC holds appear in the existing Alerts feed and Summary counts with MITRE tags.

The current attacker plans, learning feedback, grading formulas and trained
employee models remain unchanged. This prevention panel is **not applied
retroactively to red-team events**: those events already represent simulated
accesses. No historical "records stolen" number is relabelled as prevented.
There is no mailbox or workstation isolation. Caller-selected identities represent
demo principals; real deployment needs server-authenticated identities.

## Manual checks

Open `/redteam`, then **Check the work before records leave**. Choose an approved
work case. Its exact staff/customer IDs are shown; they are the bank's existing
fictional IDs, not a second set of invented loan customers.

1. Request the first approved customer twice. Both pass; one unique slot is used.
2. Change Loan Portal to Doc Export, switch reviewer and start a new session.
   The remaining budget does not reset.
3. Request the second and third approved customers, then a fourth. The fourth is
   held at a shared limit of three.
4. Enter `C-UNKNOWN`, an unassigned actor or a made-up work reference. No records
   return. Mixing valid and invalid customers holds the whole batch.
5. Open Alerts to inspect the hold and Summary to see it counted.

Restarting the API resets only the in-memory demo. PostgreSQL-backed ledgers
persist. Do not use a restart or alert dismissal as a budget-reset mechanism.

## API and verification

- `GET /workgate/cases`
- `POST /workgate/loan-portal/records`
- `POST /workgate/doc-export/records`
- `GET /workgate/cases/{work_id}/ledger`
- `POST /workgate/cases/{work_id}/close?actor=<assigned-id>`
- `GET /workgate/metrics`
- `POST /alerts/{alert_id}/dismiss` (work-gate alerts only)

Read payload: `{work_id, actor, session_id, items: [{customer_id,
 doc_type: "customer_record", version: "1"}]}`.

Run `python -m pytest` from `backend/` and `npm run build` from `frontend/`.
`test_workgate.py` uses the existing attack-plan compiler to prove fake tickets
cannot authorize reads. The full suite retains the existing LLM/mock-server,
learning-defender, remote-attacker and attacker-console tests. For separate-process
locking, configure `ZEROLEAK_TEST_DATABASE_URL` and run
`pytest tests/test_workgate_storage.py`. This optional test replaces feature state
in its test database; use a dedicated disposable database.
