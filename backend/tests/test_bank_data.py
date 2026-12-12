"""Real Kaggle customers replace the simulated ones without breaking detection."""
import csv

from app import bank_data
from app.synth import BRANCHES, generate

CITY = {"Mysuru": "MYSORE", "Bengaluru": "BANGALORE", "Mangaluru": "MANGALORE", "Hubballi": "HUBLI", "Belagavi": "BELGAUM"}


def _fake_kaggle(path, per_city=700):
    cols = ["TransactionID", "CustomerID", "CustomerDOB", "CustGender", "CustLocation", "CustAccountBalance",
            "TransactionDate", "TransactionTime", "TransactionAmount (INR)"]
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        n = 0
        for b in BRANCHES:
            for i in {"Hubballi": 100, "Bengaluru": 2000}.get(b, per_city) * [0]:  # Hubballi short: spare pool fills the gap
                n += 1
                w.writerow([f"T{n}", f"C{7000000 + n}", "1/2/85", "F", CITY[b], 1000.5, "1/8/16", 120000, 250])


def test_real_customers_replace_simulated_ones(tmp_path, monkeypatch):
    p = tmp_path / "bank_transactions.csv"
    _fake_kaggle(p)
    monkeypatch.setenv("SENTRA_BANK_CSV", str(p))
    bank_data._raw.cache_clear()
    bank_data._profiles.cache_clear()
    d = generate(seed=7)
    c = d.customers
    real = c[~c.canary]
    assert (real.source == "kaggle").all() and real.customer_id.str.startswith("C7").all()
    assert real.customer_id.is_unique
    assert (c[c.canary].source != "kaggle").all()  # trap records stay made up
    assert set(d.relationships.customer_id) <= set(c.customer_id)
    opened = d.events.customer_id.dropna()
    assert set(opened) <= set(c.customer_id)
    mys = real[real.branch == "Mysuru"]
    assert (mys.city == "MYSORE").all() and (mys.age_2016 == 31).all()
    assert (real[real.branch == "Hubballi"].city.isin(["HUBLI", "BANGALORE"])).all()


def test_off_without_the_file(monkeypatch):
    monkeypatch.delenv("SENTRA_BANK_CSV", raising=False)
    d = generate(seed=7)
    assert "source" not in d.customers and d.customers.customer_id.str.match(r"^C\d{5}$").all()
