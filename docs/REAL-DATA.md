# Real bank data (Kaggle)

Sentra can replace its made-up customers with real, anonymised customers of an Indian bank.

| Part | Source | Real or simulated |
|---|---|---|
| Customers: ID, city, birth date / age, gender, account balance | Kaggle: [Bank Customer Segmentation (1M+ Transactions)](https://www.kaggle.com/datasets/shivamb/bank-customer-segmentation), `bank_transactions.csv` | **Real** (anonymised, 2016) |
| Customer transactions (1,048,567 rows) | Same file | **Real** |
| Customer names | Made up, matching gender (the dataset has no names) | Simulated |
| Staff, logins, file opens, emails, planted attacks | `backend/app/synth.py` | Simulated: no public dataset has real bank staff logs |
| Trap (canary) records | `synth.py` | Made up on purpose |

The dataset licence is "copyright of the original authors", so the CSV is **not** in this repo. Download it yourself:

```bash
pip install kaggle six            # token in ~/.kaggle (kaggle.com/settings → API → Create New Token)
kaggle datasets download shivamb/bank-customer-segmentation -p ~/sentra-data --unzip
export SENTRA_BANK_CSV=~/sentra-data/bank_transactions.csv
```

Start the API with `SENTRA_BANK_CSV` set:

- Every simulated customer is swapped for a real customer from the branch's own city: Mysore, Bangalore, Mangalore, Hubli (plus Dharwad) or Belgaum.
- Loans, portfolios and every file the staff opened point at those real customers, so detection works unchanged.
- In Postgres, `customers` gains the real columns (city, gender, dob, age_2016, balance_inr, transactions, source).
- `customer_transactions` holds the real transactions of the 3,000 customers used.
- `kaggle_bank_transactions` holds the whole raw file. It is loaded once, which takes about 4 minutes.
- On the dashboard, the Overview shows which data is real and which is simulated.
- Each staff page lists the customers that person serves, with their real details and how often the person opened them.

Without `SENTRA_BANK_CSV`, everything stays synthetic, as before. The tests run that way.
