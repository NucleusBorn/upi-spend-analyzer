"""Generate a synthetic UPI statement so the project runs without real data."""
import random
from datetime import date, timedelta
import pandas as pd

random.seed(42)
MERCHANTS = {  # raw bank-style description template: (min, max, weight)
    "UPI/SWIGGY*ORDER{n}/Swiggy": (150, 600, 14),
    "UPI/ZOMATO*{n}/Zomato Ltd": (180, 700, 8),
    "UPI/UBER INDIA {n}/uber": (90, 450, 8),
    "UPI/OLA CABS {n}": (80, 350, 4),
    "UPI/IRCTC {n}/IRCTC": (300, 1800, 2),
    "UPI/AMAZON PAY*{n}": (200, 3500, 6),
    "UPI/BLINKIT {n}": (120, 900, 9),
    "UPI/BIGBASKET*{n}": (300, 1500, 4),
    "UPI/CAMPUS CANTEEN {n}": (40, 150, 14),
    "UPI/JIO PREPAID {n}": (299, 299, 0),
    "UPI/NETFLIX COM {n}": (199, 199, 0),
    "UPI/SPOTIFY {n}": (119, 119, 0),
    "UPI/BOOKMYSHOW {n}": (250, 700, 2),
}
FIXED = ["UPI/JIO PREPAID {n}", "UPI/NETFLIX COM {n}", "UPI/SPOTIFY {n}"]

rows, start = [], date(2026, 6, 1)
for d in range(0, 200):
    day = start + timedelta(days=d)
    for _ in range(random.choice([0, 1, 1, 2, 3])):
        tpl = random.choices(list(MERCHANTS), [m[2] for m in MERCHANTS.values()])[0]
        if MERCHANTS[tpl][2] == 0:
            continue
        lo, hi, _w = MERCHANTS[tpl]
        mult = 3 if day.isocalendar()[1] == 40 and "SWIGGY" in tpl else 1  # planted anomaly
        rows.append((day, tpl.format(n=random.randint(10000, 99999)), round(random.uniform(lo, hi) * mult, 2), "DEBIT"))
    if day.day == 5:
        for tpl in FIXED:
            rows.append((day, tpl.format(n=random.randint(10000, 99999)), MERCHANTS[tpl][0], "DEBIT"))
    if day.day == 1:
        rows.append((day, "UPI/FROM PARENTS {n}".format(n=random.randint(1000, 9999)), 8000.0, "CREDIT"))

pd.DataFrame(rows, columns=["Date", "Description", "Amount", "Type"]).to_csv("sample_statement.csv", index=False)
print(f"Wrote sample_statement.csv with {len(rows)} rows")
