"""Real bank customers from Kaggle, mapped onto the simulated bank.

Source: "Bank Customer Segmentation (1M+ Transactions)" by shivamb on Kaggle
(kaggle.com/datasets/shivamb/bank-customer-segmentation), file bank_transactions.csv:
about 1 million real, anonymised transactions from about 800,000 customers of an Indian bank.
Licence: copyright of the original authors, so the file is downloaded locally and never committed.

Set SENTRA_BANK_CSV to that file. Every simulated customer is then replaced by a real customer
from the same city as the branch (Mysuru, Bengaluru, Mangaluru, Hubballi, Belagavi), carrying their
real ID, birth date, gender, city, balance and transactions. Staff, their activity and the planted
attacks stay simulated: no public dataset has real bank staff logs. Trap (canary) records stay
made up on purpose, because nobody should ever own them.
"""
from __future__ import annotations

import dataclasses
import logging
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger("sentra.bank_data")

SOURCE = "Kaggle · Bank Customer Segmentation (1M+ transactions, real and anonymised)"
CITIES = {
    "Mysuru": ("MYSORE", "MYSURU"),
    "Bengaluru": ("BANGALORE", "BENGALURU"),
    "Mangaluru": ("MANGALORE", "MANGALURU"),
    "Hubballi": ("HUBLI", "HUBBALLI", "DHARWAD", "HUBLI DHARWAD"),
    "Belagavi": ("BELGAUM", "BELAGAVI"),
}
SPARE_POOL = "Bengaluru"  # used when a small city has fewer real customers than the branch needs


def csv_path() -> Path | None:
    p = os.getenv("SENTRA_BANK_CSV", "")
    return Path(p) if p and Path(p).exists() else None


def enabled() -> bool:
    return csv_path() is not None


@lru_cache(maxsize=2)
def _raw(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"CustomerID": str, "TransactionID": str, "CustLocation": str, "CustGender": str})
    df = df.rename(columns={"TransactionAmount (INR)": "TransactionAmountINR"})
    df["CustLocation"] = df.CustLocation.fillna("").str.strip().str.upper()
    return df


def transactions() -> pd.DataFrame:
    p = csv_path()
    return _raw(str(p)) if p else pd.DataFrame()


def _birth_year(dob: str) -> float:
    try:
        yy = int(str(dob).split("/")[-1])
    except ValueError:
        return np.nan
    if yy >= 1000:  # placeholder dates like 1/1/1800 mean "unknown"
        return np.nan
    return 1900 + yy if yy > 16 else 2000 + yy


@lru_cache(maxsize=2)
def _profiles(path: str) -> pd.DataFrame:
    """One row per real customer: their latest known details and a summary of their transactions."""
    df = _raw(path)
    last = df.sort_values("TransactionID").groupby("CustomerID").last()
    agg = df.groupby("CustomerID").agg(transactions=("TransactionID", "size"),
                                       total_inr=("TransactionAmountINR", "sum"),
                                       last_txn=("TransactionDate", "last"))
    out = last[["CustomerDOB", "CustGender", "CustLocation", "CustAccountBalance"]].join(agg)
    year = out.CustomerDOB.map(_birth_year)
    out["age_2016"] = (2016 - year).where((2016 - year).between(18, 100))  # the data is from 2016
    out = out.rename(columns={"CustGender": "gender", "CustLocation": "city", "CustAccountBalance": "balance_inr",
                              "CustomerDOB": "dob"})
    return out.reset_index().rename(columns={"CustomerID": "real_customer_id"})


def apply(data, seed: int = 42):
    """Return the dataset with every non-canary customer replaced by a real one from the same city."""
    path = csv_path()
    if not path:
        return data
    prof = _profiles(str(path))
    rng = np.random.default_rng(seed)
    cust = data.customers
    used: set[str] = set(cust[cust.canary].customer_id)  # never reuse a trap record ID
    mapping: dict[str, str] = {}
    for branch, ids in cust[~cust.canary].groupby("branch").customer_id:
        pool = prof[prof.city.isin(CITIES.get(branch, ()))].real_customer_id.sort_values().to_numpy()
        pool = rng.permutation(pool)
        picks = [c for c in pool if c not in used][: len(ids)]
        if len(picks) < len(ids):
            spare = rng.permutation(prof[prof.city.isin(CITIES[SPARE_POOL])].real_customer_id.sort_values().to_numpy())
            picks += [c for c in spare if c not in used and c not in picks][: len(ids) - len(picks)]
        used.update(picks)
        mapping.update(dict(zip(ids, picks)))
    if not mapping:
        return data
    details = prof.set_index("real_customer_id")
    customers = cust.copy()
    customers["customer_id"] = customers.customer_id.map(lambda c: mapping.get(c, c))
    real = customers.customer_id.isin(details.index)
    for col in ("city", "gender", "dob", "age_2016", "balance_inr", "transactions", "total_inr", "last_txn"):
        customers[col] = customers.customer_id.map(details[col]).where(real)
    customers["source"] = np.where(real, "kaggle", np.where(customers.canary, "trap record (made up)", "simulated"))
    rel = data.relationships.assign(customer_id=data.relationships.customer_id.map(lambda c: mapping.get(c, c)))
    events = data.events.copy()
    events["customer_id"] = events.customer_id.map(lambda c: mapping.get(c, c) if isinstance(c, str) else c)
    log.info("bank data: %s simulated customers replaced by real Kaggle customers", len(mapping))
    return dataclasses.replace(data, customers=customers, relationships=rel, events=events)
