import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Card } from "@/components/Workspace";
import { getEmployeeCustomers } from "@/lib/api";

const REASON: Record<string, string> = { loan: "Loan", rm_portfolio: "Portfolio", branch_scope: "Branch customer" };
const inr = (n: number | null) => (n == null ? "—" : `₹${Math.round(n).toLocaleString("en-IN")}`);
const PAGE = 12;

/** The customers this staff member serves. Real Kaggle customers when that data is loaded. */
export function CustomersCard({ userId }: { userId: string }) {
  const q = useQuery({ queryKey: ["employee-customers", userId], queryFn: () => getEmployeeCustomers(userId) });
  const [shown, setShown] = useState(PAGE);
  const d = q.data;
  const real = d?.items.some((c) => c.source === "kaggle");
  return (
    <Card
      title={`Customers this person serves${d ? ` · ${d.total.toLocaleString()}` : ""}`}
      sub={
        <span className="muted text-sm">
          {real ? "Real customers from a Kaggle bank dataset (anonymised)" : "Customers in this demo bank"}
        </span>
      }
    >
      {q.isLoading ? <p className="muted p-5">Loading…</p> : null}
      {q.error ? (
        <p role="alert" className="p-5 text-[var(--critical)]">
          Could not load customers.
        </p>
      ) : null}
      {d ? (
        <>
          {d.opened_outside_portfolio ? (
            <p className="border-b border-[var(--border)] bg-[var(--high-soft)] px-5 py-2 text-sm text-[var(--high)]">
              Also opened <strong>{d.opened_outside_portfolio.toLocaleString()}</strong> files of{" "}
              <strong>{d.customers_outside_portfolio.toLocaleString()}</strong> customers who are not theirs.
            </p>
          ) : null}
          <div className="overflow-x-auto">
            <table className="table text-sm">
              <thead>
                <tr>
                  <th>Customer</th>
                  <th>Why theirs</th>
                  <th>City</th>
                  <th>Age · gender</th>
                  <th className="text-right">Balance</th>
                  <th className="text-right">Bank transactions</th>
                  <th className="text-right">Opened by this person</th>
                </tr>
              </thead>
              <tbody>
                {d.items.slice(0, shown).map((c) => (
                  <tr key={c.customer_id}>
                    <td>
                      <div className="font-semibold">{c.name}</div>
                      <div className="mono muted text-xs">{c.customer_id}</div>
                    </td>
                    <td>{REASON[c.relationship] ?? c.relationship}</td>
                    <td className="capitalize">{c.city ? c.city.toLowerCase() : "—"}</td>
                    <td>
                      {c.age ? Math.round(c.age) : "—"} · {c.gender ?? "—"}
                    </td>
                    <td className="text-right">{inr(c.balance_inr)}</td>
                    <td className="text-right">
                      {c.transactions ?? "—"}
                      {c.total_inr ? <span className="muted"> · {inr(c.total_inr)}</span> : null}
                    </td>
                    <td className="text-right font-semibold">{c.times_opened}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {shown < d.items.length ? (
            <div className="p-3">
              <button className="btn" onClick={() => setShown((n) => n + 50)}>
                Show more ({(d.items.length - shown).toLocaleString()} left)
              </button>
            </div>
          ) : null}
          {real ? (
            <p className="muted px-5 pb-4 text-xs">
              IDs, city, age, gender, balance and transactions are real (Kaggle: Bank Customer Segmentation, 2016). The dataset has no
              names, so the names shown are made up.
            </p>
          ) : null}
        </>
      ) : null}
    </Card>
  );
}
