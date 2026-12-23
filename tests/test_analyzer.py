import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from analyzer import clean_merchant, categorize, parse_phonepe_text, load_statement


def test_clean_collapses_repeats_and_noise():
    assert clean_merchant("UPI/SWIGGY*ORDER12345/Swiggy") == "swiggy"
    assert clean_merchant("UPI/UBER INDIA 998/uber") == "uber"
    assert clean_merchant("UPI/NETFLIX COM 123") == "netflix"


def test_categorize():
    assert categorize(clean_merchant("UPI/SWIGGY*ORDER12345")) == "Food Delivery"
    assert categorize(clean_merchant("UPI/UBER INDIA 998")) == "Transport"
    assert categorize("random shop") == "Other"


def test_phonepe_text_parsing():
    text = "Dec 19, 2026 Paid to SWIGGY DEBIT ₹250.50\n10:15 AM Transaction ID T123\nDec 18, 2026 Received from RAHUL CREDIT ₹1,000"
    df = parse_phonepe_text(text)
    assert len(df) == 2
    assert df.amount.tolist() == [250.5, 1000.0] and df.type.tolist() == ["DEBIT", "CREDIT"]


def test_csv_loads_and_categorizes():
    df = load_statement(os.path.join(os.path.dirname(os.path.dirname(__file__)), "sample_statement.csv"))
    assert {"date", "merchant", "category", "amount", "type"} <= set(df.columns)
    assert (df.category == "Other").mean() < 0.1


def test_csv_with_title_line_above_header():
    import io
    csv_text = ('Transaction statement for 0000000000,,,,\n\nDate,Time,Transaction Details,Type,Amount\n'
                '"Dec 19, 2026",10:15 AM,Paid to SWIGGY,DEBIT,"\u20b91,250.50"\n'
                '"Dec 18, 2026",09:00 AM,Received from RAHUL,CREDIT,\u20b9500\n')
    df = load_statement(io.StringIO(csv_text))
    assert df.amount.tolist() == [1250.5, 500.0]
    assert df.type.tolist() == ["DEBIT", "CREDIT"] and df.category.iloc[0] == "Food Delivery"


def test_gpay_one_line_layout():
    from analyzer import parse_gpay_text
    text = ("01 November 2026 - 30 November 2026 \u20b9142 \u20b90\n"
            "02 Nov, 2026 Paid to SHOP ONE \u20b924\n11:30 AM UPI Transaction ID: 630616550602\nPaid by State Bank of India 9824\n"
            "26 Nov, 2026 Paid to Google Play \u20b989\n12:58 PM UPI Transaction ID: 304182183306\n"
            "27 Nov, 2026 Received from FRIEND \u20b91,029.50\nNote: footer text")
    df = parse_gpay_text(text)
    assert df.raw.tolist() == ["SHOP ONE", "Google Play", "FRIEND"]
    assert df.amount.tolist() == [24.0, 89.0, 1029.5]
    assert df.type.tolist() == ["DEBIT", "DEBIT", "CREDIT"]
    assert df.date.dt.strftime("%Y-%m-%d").tolist() == ["2026-11-02", "2026-11-26", "2026-11-27"]


def test_gpay_multi_line_layout():
    from analyzer import parse_gpay_text
    text = "02 Nov, 2026\n11:30 AM\nPaid to SHOP ONE\nUPI Transaction ID: 1\nPaid by Bank 9824\n\u20b924\n26 Nov, 2026\n12:58 PM\nPaid to Google Play\n\u20b989"
    df = parse_gpay_text(text)
    assert df.raw.tolist() == ["SHOP ONE", "Google Play"] and df.amount.tolist() == [24.0, 89.0]


PAYTM_SAMPLE = """Paytm Statement for Total Money Paid Total Money Received
19 DEC'26 - 18 JAN'27 - Rs.100 + Rs.50
Passbook Payments History
18 Jan Refund from SHOP Note: Refund for State Bank + Rs.50
10:25 PM
UPI ID: x@ybl 3017628256 Of India - 24
UPI Ref No: 186722239839 Tag:
#\u21a9\ufe0f Refund
Page 1 of 2
30 Dec Paid to Maa Mangala Store Tag: State Bank - Rs.1,012.50
8:05 PM
UPI ID: q350033049@ybl on # Food Of India - 24
UPI Ref No: 321773165726
19 Dec Money sent to Some Friend Tag: State Bank - Rs.30
7:47 PM
UPI ID: f@fam # Money Transfer Of India - 24
UPI Ref No: 321771040895
"""


def test_paytm_parsing_year_rollover_and_tags():
    from analyzer import parse_paytm_text, _finalize
    df = _finalize(parse_paytm_text(PAYTM_SAMPLE))
    assert df.date.tolist() == ["2027-01-18", "2026-12-30", "2026-12-19"]
    assert df.amount.tolist() == [-50.0, 1012.5, 30.0]          # the refund reduces spending
    assert df.type.tolist() == ["DEBIT", "DEBIT", "DEBIT"]
    assert df.merchant.tolist() == ["shop", "maa mangala store", "some friend"]
    assert df.category.tolist() == ["Refunds", "Food & Dining", "Transfers"]


def _frame(rows, source="X"):
    import pandas as pd
    df = pd.DataFrame(rows, columns=["date", "raw", "amount", "type"])
    df["merchant"], df["category"], df["source"] = df["raw"].str.lower(), "Food & Dining", source
    return df


def test_combine_dedupes_across_files_but_keeps_repeats_within_a_file():
    from analyzer import combine
    rows = [("2026-12-01", "Shop", 30.0, "DEBIT"), ("2026-12-01", "Shop", 30.0, "DEBIT"), ("2026-12-02", "Other", 5.0, "DEBIT")]
    overlap = [("2026-12-01", "Shop", 30.0, "DEBIT"), ("2026-12-01", "Shop", 30.0, "DEBIT")]
    out = combine([_frame(rows), _frame(overlap)])
    assert len(out) == 3 and out.amount.sum() == 65.0   # real repeat kept, overlap removed


def test_combine_dedupes_by_ref():
    from analyzer import combine
    a, b = _frame([("2026-12-01", "Shop", 30.0, "DEBIT")]), _frame([("2026-12-01", "Shop", 30.0, "DEBIT")])
    a["ref"], b["ref"] = "R1", "R1"
    assert len(combine([a, b])) == 1


def test_analytics_helpers():
    import pandas as pd
    from analyzer import kpis, daily_spend, spend_by_period, month_cumulative, weekday_stats, calendar_heatmap, insights
    rows = [("2026-11-28", "Cafe", 100.0, "DEBIT"), ("2026-12-01", "Cafe", 50.0, "DEBIT"),
            ("2026-12-05", "Cafe", 200.0, "DEBIT"), ("2026-12-06", "Cafe", 150.0, "DEBIT"), ("2026-12-06", "Mom", 500.0, "CREDIT")]
    df = _frame(rows)
    k = kpis(df)
    assert k["spent"] == 500.0 and k["received"] == 500.0 and k["txns"] == 4 and k["days"] == 9
    d = daily_spend(df)
    assert len(d) == 9 and d.spend.sum() == 500.0
    g, unit = spend_by_period(df)
    assert unit == "Month" and set(g.period) == {"2026-11", "2026-12"}
    m = month_cumulative(df)
    assert m[m.month == "2026-12"].cumulative.iloc[-1] == 400.0
    assert len(weekday_stats(df)) == 7 and set(calendar_heatmap(df).columns) == {"week", "weekday", "spend"}
    assert any("biggest category" in s for s in insights(df))


def test_categorize_matches_word_starts_only():
    from analyzer import categorize
    assert categorize("ola cabs") == "Transport" and categorize("bhola shankar ray") == "Other"
    assert categorize("golden bakery") == "Food & Dining" and categorize("digigold") == "Investments"


FAM_SAMPLE = """STATEMENT FOR STATEMENT PERIOD
Harshit Raj 18 Nov 2026 - 19 Dec 2026
Date & Time Transaction Details Amount Closing balance
18 Dec 2026 To Magnetic Square Imfl On Shop \u20b9199.00 \u20b90.47
06:40 PM UPI ID: q085537167@ybl
Txn ID: TOTud2612181310529CE77993204F4D1880
UTR: 635286270257
18 Dec 2026 From Harshit Raj \u20b9150.00 \u20b9199.47
06:39 PM Txn ID: FMPIB7224651309
17 Dec 2026 From Samiksha Pandit \u20b91,500.00 \u20b9400.47
06:01 PM Txn ID: SBI123
29 Nov 2026 To Digigold \u20b910.00 -
02:54 PM Txn ID: FMPIB01a2269e
Page 1 of 1"""


def test_fam_parsing_self_transfers_and_totals():
    from analyzer import parse_fam_text, _finalize
    df = _finalize(parse_fam_text(FAM_SAMPLE), "Fam")
    assert df.type.tolist() == ["DEBIT", "SELF", "CREDIT", "DEBIT"]
    assert df.amount.tolist() == [199.0, 150.0, 1500.0, 10.0]
    assert df.ref.iloc[0].startswith("TOTud") and df.category.tolist()[1] == "Self transfer"
    assert df.category.tolist()[0] == "Liquor" and df.category.tolist()[3] == "Investments"


def test_payee_kind_from_upi_id():
    from analyzer import payee_kind
    for shop in ("q085537167@ybl", "paytmqr6or2xf@ptys", "bharatpe.9h0b0r0u7f683589@unitype", "gpay-12207850017@okbizaxis",
                 "vyapar.172098668513@hdfcbank", "paytm.s10sf2u@pta"):
        assert payee_kind(shop) == "shop", shop
    for person in ("rajiv.pointer2005@okhdfcbank", "******4747@axl", "aniketpurkayastha@fam", "kumari86akanksha@oksbi"):
        assert payee_kind(person) == "person", person
    assert payee_kind("") == "" and payee_kind("something@weirdbank") == ""


def test_shops_and_people_become_categories_and_labels_override(tmp_path):
    from analyzer import parse_fam_text, _finalize, load_labels, apply_labels, save_labels
    import pandas as pd
    text = ("STATEMENT FOR STATEMENT PERIOD\nHarshit Raj 18 Nov 2026 - 19 Dec 2026\n"
            "18 Dec 2026 To Corner Shop \u20b950.00 \u20b91.00\n06:40 PM UPI ID: q085537167@ybl\nTxn ID: A1\n"
            "17 Dec 2026 To Rajiv Rout \u20b960.00 \u20b91.00\n06:40 PM UPI ID: rajiv@okhdfcbank\nTxn ID: A2\n")
    df = _finalize(parse_fam_text(text), "Fam")
    assert df.category.tolist() == ["Shops (local)", "People"]
    path = str(tmp_path / "merchants.csv")
    save_labels(pd.DataFrame({"match": ["corner shop"], "category": ["Groceries"]}), path)
    save_labels(pd.DataFrame({"match": ["corner shop"], "category": ["Food & Dining"]}), path)   # replaces, no duplicate
    assert len(load_labels(path)) == 1
    out = apply_labels(df, load_labels(path))
    assert out.category.tolist() == ["Food & Dining", "People"]


def test_budget_status_pace_and_persistence(tmp_path):
    from analyzer import budget_status, save_budgets, load_budgets
    rows = [("2026-12-01", "Cafe", 400.0, "DEBIT"), ("2026-12-10", "Cafe", 600.0, "DEBIT"),
            ("2026-12-10", "Bus", 50.0, "DEBIT"), ("2026-11-20", "Cafe", 100.0, "DEBIT")]
    df = _frame(rows)
    df["category"] = df["raw"].map({"Cafe": "Food", "Bus": "Transport"})
    st = budget_status(df, {"Food": 2000, "Transport": 40, "Rent": 500}).set_index("category")
    assert st.loc["Food", "spent"] == 1000.0 and st.loc["Food", "status"] == "watch"      # 1000 in 10 days -> ~3100
    assert round(st.loc["Food", "projected"]) == 3100
    assert st.loc["Transport", "status"] == "over" and st.loc["Rent", "status"] == "ok"
    path = str(tmp_path / "b.json")
    save_budgets({"Food": 2000, "Skip": 0}, path)
    assert load_budgets(path) == {"Food": 2000.0}


def test_summary_has_no_names_and_small_payment_insight():
    from analyzer import summary_markdown, insights
    rows = [("2026-12-%02d" % (i + 1), "Secret Person", 20.0, "DEBIT") for i in range(12)] + [("2026-12-20", "Big Shop", 900.0, "DEBIT")]
    df = _frame(rows)
    text = summary_markdown(df)
    assert "secret person" not in text.lower() and "big shop" not in text.lower() and "Total spent: ₹1,140" in text
    assert any("under ₹100" in s for s in insights(df))
    named = " ".join(insights(df, names=True)).lower()
    assert "secret person" in named and "big shop" in named          # names appear only when asked for


NAVI_SAMPLE = """Some Holder
+91 9000000000
Transaction statement from 20 Dec 2025 to 20 Dec 2026
Date Transaction details Account Amount
3 Dec 2026 Paid to OM PRAKASH KESHRI \u20b915
State Bank of India
5:24 PM UPI txn ID: 007673027830 - 9824
Note: Paid super fast with Navi UPI
13 Mar 2026 Received from Rohit Sagar Nayak \u20b911
State Bank of India
5:43 PM UPI txn ID: 001166248663 - 9824
8 Jul 2026 Paid to SWIGGY INSTAMART \u20b91,273
5:42 PM UPI txn ID: 003265629305 - 9824
9 Jul 2026 Refund from SWIGGY INSTAMART \u20b9100
5:42 PM UPI txn ID: 003265629999 - 9824
10 Jul 2026 Paid to Some Holder \u20b950
5:42 PM UPI txn ID: 003265629000 - 9824"""


def test_navi_parsing():
    from analyzer import parse_navi_text, _finalize
    df = _finalize(parse_navi_text(NAVI_SAMPLE), "Navi")
    assert df.date.tolist() == ["2026-12-03", "2026-03-13", "2026-07-08", "2026-07-09", "2026-07-10"]
    assert df.amount.tolist() == [15.0, 11.0, 1273.0, -100.0, 50.0]
    assert df.type.tolist() == ["DEBIT", "CREDIT", "DEBIT", "DEBIT", "SELF"]
    assert df.ref.iloc[0] == "007673027830" and df.category.iloc[2] == "Groceries"


def test_account_label_is_the_same_across_apps():
    from analyzer import account_label
    assert account_label("State Bank Of India", "24") == account_label("State Bank of India", "9824") == "State Bank of India ••24"


def test_accounts_read_from_each_statement_type():
    from analyzer import parse_gpay_text, parse_paytm_text, parse_navi_text, parse_fam_text
    g = parse_gpay_text("02 Nov, 2026 Paid to SHOP \u20b924\n11:30 AM UPI Transaction ID: 1\nPaid by State Bank of India 9824")
    assert g.account.tolist() == ["State Bank of India ••24"]
    p = parse_paytm_text("Paytm Statement for\n19 DEC'26 - 18 JAN'27\nAccounts Payment made Payment received\n"
                         "State Bank Of India - 24 Rs.7,769 Rs.6,230\n(30 Payments)\n18 Dec Paid to SHOP Tag: State Bank - Rs.12\n")
    assert p.account.tolist() == ["State Bank of India ••24"]
    n = parse_navi_text(NAVI_SAMPLE.replace("5:24 PM UPI txn ID: 007673027830 - 9824", "5:24 PM UPI txn ID: 007673027830 - 9824"))
    assert n.account.iloc[0] == "State Bank of India ••24" and n.account.iloc[2] == ""
    f = parse_fam_text(FAM_SAMPLE)
    assert set(f.account) == {"Fam wallet"}


def test_period_presets_count_back_from_latest_transaction():
    from datetime import date
    from analyzer import period_bounds
    lo, hi = date(2025, 1, 1), date(2026, 12, 18)
    assert period_bounds(lo, hi, "1 month") == (date(2026, 11, 19), hi)
    assert period_bounds(lo, hi, "1 year") == (date(2025, 12, 19), hi)
    assert period_bounds(date(2026, 12, 1), hi, "6 months") == (date(2026, 12, 1), hi)   # never before the data starts
    assert period_bounds(lo, hi, "All time") == (lo, hi)


def test_bank_narration_becomes_a_clean_merchant():
    from analyzer import clean_merchant, categorize
    assert clean_merchant("TO TRANSFER-UPI/DR/527719123456/SWIGGY/YESB/swiggy@yesb/Payment") == "swiggy"
    assert categorize(clean_merchant("BY TRANSFER-UPI/CR/527719123457/RAHUL KUMAR/SBIN/rahul@sbi/")) == "Other"
    assert clean_merchant("UPI/SWIGGY*ORDER12345/Swiggy") == "swiggy"          # the other style still works


def test_excel_statement_with_title_rows(tmp_path):
    import openpyxl
    from datetime import datetime
    from analyzer import load_statement
    wb = openpyxl.Workbook(); ws = wb.active
    ws.append(["Account Statement for XXXX1234"]); ws.append([])
    ws.append(["Txn Date", "Value Date", "Description", "Ref No./Cheque No.", "Debit", "Credit", "Balance"])
    ws.append([datetime(2026, 12, 3), datetime(2026, 12, 3), "TO TRANSFER-UPI/DR/527719123456/SWIGGY/YESB/swiggy@yesb/Pay", "X1", 250.5, None, 1000])
    ws.append([datetime(2026, 12, 4), datetime(2026, 12, 4), "BY TRANSFER-UPI/CR/527719123999/RAHUL/SBIN/r@sbi/", "X2", None, 1500, 2500])
    path = tmp_path / "stmt.xlsx"; wb.save(path)
    df = load_statement(str(path))
    assert df.date.tolist() == ["2026-12-03", "2026-12-04"] and df.amount.tolist() == [250.5, 1500.0]
    assert df.type.tolist() == ["DEBIT", "CREDIT"] and df.merchant.iloc[0] == "swiggy" and df.category.iloc[0] == "Food Delivery"


def _navi_pdf(path):
    import os
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    font = next((p for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                             "C:/Windows/Fonts/arial.ttf") if os.path.exists(p)), None)
    pdfmetrics.registerFont(TTFont("RupeeFont", font))
    c = canvas.Canvas(str(path)); c.setFont("RupeeFont", 11); y = 800
    for line in ["Some Holder", "+91 9000000000", "Transaction statement from 20 Dec 2025 to 20 Dec 2026",
                 "3 Dec 2026 Paid to OM PRAKASH KESHRI \u20b915", "State Bank of India",
                 "5:24 PM UPI txn ID: 007673027830 - 9824"]:
        c.drawString(40, y, line); y -= 20
    c.save()


def test_password_protected_pdf(tmp_path):
    import pikepdf
    from analyzer import load_statement
    plain, locked = tmp_path / "plain.pdf", tmp_path / "locked.pdf"
    _navi_pdf(plain)
    assert load_statement(str(plain)).amount.tolist() == [15.0]            # the unlocked file parses
    with pikepdf.open(plain) as pdf:
        pdf.save(locked, encryption=pikepdf.Encryption(user="secret123", owner="secret123"))
    for pw, expect in ((None, "password-protected"), ("wrong", "did not open")):
        try:
            load_statement(str(locked), password=pw)
            assert False, "should have failed"
        except ValueError as e:
            assert expect in str(e)
    df = load_statement(str(locked), password="secret123")
    assert df.amount.tolist() == [15.0] and df.source.iloc[0] == "Navi"


def test_coverage_table_and_guides():
    import pandas as pd
    from analyzer import coverage_table
    from guides import GUIDES
    df = _frame([("2026-12-01", "A", 1.0, "DEBIT"), ("2026-12-09", "B", 2.0, "DEBIT")], source="Paytm")
    df["account"] = "State Bank of India \u2022\u202224"
    row = coverage_table(df).iloc[0]
    assert (row["App"], row["From"], row["To"], row["Transactions"]) == ("Paytm", "2026-12-01", "2026-12-09", 2)
    for name, g in GUIDES.items():                          # every guide fills its placeholders without error
        assert all(step.format(period="last 6 months", start="21 Jun 2026", end="20 Dec 2026") for step in g["steps"]), name
