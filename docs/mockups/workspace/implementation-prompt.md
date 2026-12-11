# Implement the ZeroLeak bank security workspace

Implement the approved mockup in the existing ZeroLeak application. Use `mockup/index.html` and `mockup/styles.css` as the visual reference. Work in `zero_day/frontend` and keep its React, TypeScript, Vite, React Router, and TanStack Query setup. Use the mockup's three role workspaces, left navigation, manager dashboard, analyst investigation layout, employee forms, and UI decision chart. Keep the existing standalone mockup available for comparison.

## Connect the screens to existing data

Use `frontend/src/lib/api.ts` and verify field semantics in `backend/app/main.py` and `backend/app/workgate/router.py`. Keep the existing API base configuration, typed request client, and component behavior where possible. Reuse the existing severity badge, risk meter, person cell, tables, charts, case queue, timeline, and WorkGate components when adapting the layout.

| Screen | Data and behavior |
|---|---|
| Manager overview | Use `getOverview()` for monitored staff, records at risk, contained accounts, trends, severity breakdown, and the actual `period.start` to `period.end`. Label `kpis.alerts` “Total alerts.” If the card says “Open alerts,” use `getAlerts({status: "open"}).total`. Label charts using the scope of their source data. |
| Employee risk priorities | Use `overview.top_risky`, preserving its server ranking by peak daily score and cumulative risk. Show the score under its actual metric name and scale. Use `user_id` to link to employee detail and join related alerts. Use the authorized name only when the API returns it as unmasked. Otherwise render the pseudonym. Use `getEmployees()` or `getEmployee()` if the view needs `max_severity`. |
| Manager review and reports | Use real incident summaries, counts, trends, and available containment records. Use `getAlert(alertId)` for case summaries and `getEmployee(userId)` for current employee containment details. Label containment as simulated where the API identifies it as such. An open alert is not automatically an escalation. Only show an approval queue and decision history if a persisted workflow backs those screens. |
| Analyst queue and investigation | Use `getAlerts()` for filters supported by the API and `getAlert(alertId)` for rule hits, reasons, graph, report summary, and containment. Use `getEmployee(userId)` for timeline and recent events. Keep severity and lifecycle status separate. Use the API total and ensure the UI accounts for the existing 500-item limit. Keep recent employee events labeled as such. Bank-wide event search and an asset inventory require their own data sources. |
| Employee reports and My Access | Employee submissions and status need an authenticated, persisted workflow shared with the analyst queue. WorkGate's current routes support cases, a ledger, and record verification. Reuse that contract for supported access flows. A form that submits a business reason for manual review requires a separate persisted workflow. Keep customer records and analyst evidence out of the employee reporting view. |

Keep **High**, **Medium**, and **Low** visible and meaningful. The API also returns **Critical**. Preserve it as a distinct severity above High in queues, filters, counts, and case details. Preserve the API's `open`, `contained`, and `dismissed` states. Use `containEmployee()` and `releaseEmployee()` with authorized controls and invalidate affected overview, employee, and alert queries after success. Use the employee ID for these mutations. Preserve any existing dismiss behavior through the existing alert endpoint.

## Assign workspaces at sign-in

Use a work-email sign-in flow with no role dropdown. Assign Manager, Analyst, or Employee from a server-verified identity and role mapping. An email suffix, frontend flag, or client-supplied WorkGate actor cannot establish authority. Keep role checks and record-level scope on the server for both reads and mutations. Managers see their assigned scope, analysts see their authorized investigation scope, and employees see their own reports and access requests. HR or detector roles in `EmployeeRef.role` are separate from application roles.

If this repository lacks verified auth or role-scoped endpoints, isolate the mockup account selector behind an explicit demo mode. Treat the live role-specific data flow as incomplete until the server enforces the access rules. For any missing workflow in the mockup, identify the API gap and either implement a minimal persisted, authorized flow or show a clear unavailable state. Never display browser-only data as a saved incident, decision, or audit record.

## Verify the integration

- Keep existing case and staff deep links working, including redirects in `App.tsx`. Leave proof and replay features available through their existing routes for authorized users.
- Render loading, empty, error, and stale-data states. Use the server's reporting dates and records. Avoid hardcoded totals, names, timestamps, or scores in the integrated views.
- Verify the manager dashboard and risk ranking against the running backend. Check masked names, a Critical alert, a WorkGate alert, missing optional fields, and an empty result.
- Verify analyst case drill-down, successful mutation refresh, and error handling. Check that a failed action leaves the displayed status accurate.
- Verify direct URL and API access for each role, including attempts to read another employee's record. If employee reports are implemented, verify that submission and analyst status updates survive reload and appear to the right employee.
- Run the project's existing build and relevant tests. In the handoff, state which screens use existing data, which needed new APIs, and which remain demo-only.
