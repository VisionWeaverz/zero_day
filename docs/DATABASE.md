# ZeroLeak database and sign-in

ZeroLeak keeps its data in PostgreSQL 16 when `DATABASE_URL` is set. Without it, everything stays in memory, and account locks go to `backend/runs/account_locks.json`.

## Run Postgres locally (Podman or Docker)

```bash
podman run -d --name zeroleak-pg -p 127.0.0.1:5433:5432 \
  -e POSTGRES_USER=zeroleak -e POSTGRES_DB=zeroleak -e POSTGRES_PASSWORD=<choose one> \
  -v zeroleak_pg:/var/lib/postgresql/data docker.io/library/postgres:16-alpine
```

Then start the API with:

- `DATABASE_URL=postgresql+psycopg://zeroleak:<password>@127.0.0.1:5433/zeroleak`
- `ZEROLEAK_AUTH_SECRET=<long random string>`: signs sign-in tokens, so they survive a restart.
- `ZEROLEAK_DEMO_PASSWORD=<password>`: creates the demo logins on first start.

## Open it in a viewer

In DBeaver, pgAdmin or `psql`, connect to host `127.0.0.1`, port `5433`, database `zeroleak`, user `zeroleak`.

| Table or view | What is in it |
|---|---|
| `employees` | Staff: ID, name, role, branch, usual device |
| `customers` | Bank customers, with a made-up name; `canary` marks trap records |
| `employee_customers` | Which customers each staff member serves, and why (loan, ticket, visit) |
| `employee_customer_list` (view) | The same, with staff and customer names |
| `events` | Every action: logins, file opens, emails, zips |
| `employee_logs` (view) | Events with the staff member's and customer's names |
| `user_days`, `alerts`, `data_at_risk` | Risk results per person per day, alerts, files at risk |
| `account_locks` | Locked accounts, with the manager's and the employee's reasons |
| `workgate_state` | Work check: approved work, ledger of file requests, held requests |
| `app_users` | Logins: email, role, staff ID, scrypt password hash (never the password) |

## Sign-in and roles

- `POST /auth/login` checks the email and password and returns a token that lasts 12 hours.
- Every endpoint checks the role on the server:
  - Managers and analysts see staff, alerts and locks.
  - Employees see only their own account and work, and can open files only as themselves.
- Demo logins: `manager@bankofdemo.in`, `analyst@bankofdemo.in`, and `firstname.lastname@bankofdemo.in` for each staff member, for example `asha.rao@bankofdemo.in`.
