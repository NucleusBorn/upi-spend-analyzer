"""Core logic: load -> clean -> categorize -> SQLite -> insights."""
import logging
import re
import sqlite3
import pandas as pd

logging.getLogger("pdfminer").setLevel(logging.ERROR)   # silence harmless font warnings from PDF reading

RULES = {
    "Groceries": ["blinkit", "bigbasket", "zepto", "instamart", "dmart"],
    "Food Delivery": ["swiggy", "zomato", "eatsure"],
    "Campus Food": ["canteen", "mess", "cafe", "tea", "juice"],
    "Transport": ["uber", "ola", "rapido", "metro"],
    "Travel": ["irctc", "redbus", "makemytrip", "indigo", "railways"],
    "Shopping": ["amazon", "flipkart", "myntra", "ajio"],
    "Subscriptions": ["netflix", "spotify", "hotstar", "youtube", "google play"],
    "Bills & Recharge": ["jio", "airtel", "vodafone", "electricity"],
    "Entertainment": ["bookmyshow", "pvr", "inox"],
    "Health": ["medical", "pharmacy", "pharma", "medicos", "clinic"],
    "Food & Dining": ["sweets", "dominos", "bakery", "restaurant", "egg store", "kitchen"],
    "Stay": ["guest house", "lodge"],
    "Investments": ["digigold"],
    "Liquor": ["imfl"],
}
DATE_COLS = ["date", "txn date", "transaction date", "value date"]
AMT_COLS = ["amount", "debit", "withdrawal", "withdrawals"]
TYPE_COLS = ["type", "transaction type", "dr/cr", "debit/credit", "cr/dr"]
DESC_COLS = ["transaction details", "description", "details", "narration", "merchant", "particulars"]


NOISE = {"order", "ltd", "limited", "pvt", "india", "com", "paid", "to", "received", "from", "payment", "upi"}


def clean_merchant(raw: str) -> str:
    """'UPI/SWIGGY*ORDER123/Swiggy' -> 'swiggy'. Strips ids, prefixes, noise words and repeats."""
    s = str(raw).lower()
    narration = re.search(r"upi/(?:dr|cr)/\d+/([^/]+)/", s)   # bank statements: UPI/DR/<ref>/<name>/<bank>/...
    if narration:
        s = narration.group(1)
    s = re.sub(r"[*/_\-@.,]", " ", s)
    s = re.sub(r"\d+", " ", s)
    words = [w for w in s.split() if w not in NOISE]
    return " ".join(dict.fromkeys(words))  # drop repeated words, keep order


def categorize(merchant: str) -> str:
    """First category with a keyword that starts a word ('ola' matches 'ola cabs', not 'bhola')."""
    for cat, words in RULES.items():
        if re.search(r"\b(?:" + "|".join(map(re.escape, words)) + ")", merchant):
            return cat
    return "Other"


def _pick(cols, options):
    for o in options:
        if o in cols:
            return o
    raise ValueError(f"None of {options} found in columns: {list(cols)}")


def _parse_dates(col: pd.Series) -> pd.Series:
    """ISO dates first (unambiguous); otherwise day-first, the Indian bank convention."""
    iso = pd.to_datetime(col, format="%Y-%m-%d", errors="coerce")
    return iso if iso.notna().all() else pd.to_datetime(col, dayfirst=True, errors="coerce")


# Paytm labels each payment itself; used when the keyword rules find nothing.
TAG_MAP = {"food": "Food & Dining", "groceries": "Groceries", "shopping": "Shopping", "travel": "Travel",
           "money transfer": "Transfers", "money received": "Income", "refund": "Refunds",
           "entertainment": "Entertainment", "bill payments": "Bills & Recharge",
           "mobile recharge": "Bills & Recharge", "health": "Health", "education": "Education"}


# UPI ID shapes. Shop/business QR codes vs ids that belong to a person.
SHOP_ID = re.compile(r"paytmqr|paytm[.\-]|bharatpe|vyapar|getepay|okbizaxis|ibkpos|\.mab@|\.rzp@|cashfreensdl|"
                     r"^q\d{6,}@|^zo\d+@|\d{6,}@(?:hdfcbank|icici|pnb|axb|yesbank)|upi@|pay[a-z]+@", re.I)
PERSON_ID = re.compile(r"^\*+\d|@ok(?:axis|hdfcbank|sbi|icici)$|@fam$|@(?:ibl|axl|ybl|ptyes|superyes)$", re.I)


def payee_kind(upi_id: str) -> str:
    """'shop', 'person' or '' (unknown) from a UPI ID such as q123456789@ybl or name@oksbi."""
    u = str(upi_id or "").strip()
    if not u:
        return ""
    if SHOP_ID.search(u):
        return "shop"
    return "person" if PERSON_ID.search(u) else ""


def account_label(bank: str, digits: str) -> str:
    """'State Bank Of India', '9824' -> 'State Bank of India ••24'. Paytm only shows 2 digits,
    so the last 2 are used everywhere and one account looks the same in every app."""
    bank = re.sub(r"\s+", " ", str(bank)).strip().title().replace(" Of ", " of ")
    digits = re.sub(r"\D", "", str(digits))[-2:]
    return f"{bank} ••{digits}" if bank and digits else bank


def _finalize(out: pd.DataFrame, source: str = "") -> pd.DataFrame:
    out = out.dropna(subset=["date", "amount"]).copy()
    out["source"] = source
    out["merchant"] = out["raw"].map(clean_merchant)
    cat = out["merchant"].map(categorize)
    if "tag" in out:
        from_tag = out["tag"].fillna("").str.lower().map(TAG_MAP).fillna("Other")
        cat = cat.where(cat != "Other", from_tag)
    if "upi_id" in out:
        kind = out["upi_id"].fillna("").map(payee_kind).map({"shop": "Shops (local)", "person": "People"}).fillna("Other")
        cat = cat.where(cat != "Other", kind)
    out["category"] = cat.where(out["type"] != "SELF", "Self transfer")
    out["date"] = out["date"].dt.strftime("%Y-%m-%d")
    return out.reset_index(drop=True)


def _from_frame(df: pd.DataFrame, source: str = "CSV") -> pd.DataFrame:
    """Map a raw statement table (CSV or PDF table) to date/raw/amount/type."""
    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    d, desc = _pick(df.columns, DATE_COLS), _pick(df.columns, DESC_COLS)
    out = pd.DataFrame({"date": _parse_dates(df[d]), "raw": df[desc].astype(str)})
    if "debit" in df.columns and "credit" in df.columns:
        deb = pd.to_numeric(df["debit"].astype(str).str.replace(",", ""), errors="coerce").fillna(0)
        cre = pd.to_numeric(df["credit"].astype(str).str.replace(",", ""), errors="coerce").fillna(0)
        out["amount"] = deb.where(deb > 0, cre)
        out["type"] = deb.gt(0).map({True: "DEBIT", False: "CREDIT"})
    else:
        out["amount"] = pd.to_numeric(df["amount"].astype(str).str.replace(r"[^\d.]", "", regex=True), errors="coerce")
        t = df[_pick(df.columns, TYPE_COLS)].astype(str).str.upper()
        out["type"] = t.map(lambda v: "DEBIT" if ("DEBIT" in v or v.strip() in ("DR", "D")) else "CREDIT")
    return _finalize(out, source)


# PhonePe PDF line, e.g. "Dec 19, 2024 Paid to SWIGGY DEBIT ₹250"
PHONEPE_LINE = re.compile(
    r"^([A-Z][a-z]{2} \d{1,2}, \d{4})\s+(.*?)\s+(DEBIT|CREDIT)\s+(?:₹|INR|Rs\.?)?\s*([\d,]+(?:\.\d+)?)",
    re.I)


def parse_phonepe_text(text: str) -> pd.DataFrame:
    rows = []
    for line in text.splitlines():
        m = PHONEPE_LINE.match(line.strip())
        if m:
            dt, desc, typ, amt = m.groups()
            rows.append((pd.to_datetime(dt, format="%b %d, %Y", errors="coerce"), desc,
                         float(amt.replace(",", "")), typ.upper()))
    return pd.DataFrame(rows, columns=["date", "raw", "amount", "type"])


# Google Pay PDF. Depending on the extractor, a transaction is either one line
#   "02 Nov, 2026 Paid to SHOP ₹24"  (+ time / ID / bank lines)
# or several lines with the amount last. Split on dates, then search each block.
GPAY_DATE = re.compile(r"(\d{1,2}\s?[A-Za-z]{3,9},\s?\d{4})")
GPAY_WHO = re.compile(r"(Paid to|Payment to|Received from|Self transfer to)\s+([^\n₹]+?)\s*(?=₹|UPI Transaction|\n|\Z)", re.I)
GPAY_PAID_BY = re.compile(r"Paid by (.+?)\s+(\d{2,4})\s*$", re.M)
GPAY_AMT = re.compile(r"(?:₹|INR|Rs\.?)\s*([\d,]+(?:\.\d+)?)")


def parse_gpay_text(text: str) -> pd.DataFrame:
    rows, marks = [], list(GPAY_DATE.finditer(text))
    for i, m in enumerate(marks):
        block = text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        who, amt, by = GPAY_WHO.search(block), GPAY_AMT.search(block), GPAY_PAID_BY.search(block)
        if not (who and amt):
            continue
        d = re.sub(r"[\s,]", "", m.group(1))
        date = pd.to_datetime(d, format="%d%b%Y", errors="coerce")
        if pd.isna(date):
            date = pd.to_datetime(d, format="%d%B%Y", errors="coerce")
        rows.append((date, who.group(2).strip(), float(amt.group(1).replace(",", "")),
                     "CREDIT" if who.group(1).lower().startswith("received") else "DEBIT",
                     account_label(*by.groups()) if by else ""))
    return pd.DataFrame(rows, columns=["date", "raw", "amount", "type", "account"])


# Paytm PDF. One row per transaction; the year is only in the header ("19 NOV'26 - 18 DEC'26"):
#   "18 Dec Paid to REDBUS Note: 730... State Bank - Rs.2,572.50"
PAYTM_KINDS = r"(?:Paid to|Money sent to|Received from|Refund from|Payment to)"
PAYTM_ROW = re.compile(rf"^(\d{{1,2}}) ([A-Z][a-z]{{2}}) (?={PAYTM_KINDS}\b)", re.M)
PAYTM_WHO = re.compile(rf"({PAYTM_KINDS})\s+(.+?)(?=\s+(?:Note:|Tag:)|\s+[A-Z][A-Za-z]+ Bank\b|\s+[-+]\s*Rs|\s*\n|\s*\Z)")
PAYTM_AMT = re.compile(r"([+-])\s*Rs\.?\s*([\d,]+(?:\.\d+)?)")
PAYTM_REF = re.compile(r"UPI Ref No:\s*(\d+)")
PAYTM_TAG = re.compile(r"#[^\w\n]*(Money Transfer|Money Received|Bill Payments|Mobile Recharge|[A-Za-z]+)")
PAYTM_ACCT = re.compile(r"^Accounts[^\n]*\n(.+?) - (\d{2,4}) Rs\.", re.M)
PAYTM_RANGE = re.compile(r"(\d{1,2}) ([A-Za-z]{3})'(\d{2})\s*-\s*(\d{1,2}) ([A-Za-z]{3})'(\d{2})")


def _paytm_date(day, mon, start, end):
    for yr in range(start.year, end.year + 1):
        d = pd.to_datetime(f"{day} {mon} {yr}", format="%d %b %Y", errors="coerce")
        if pd.notna(d) and start <= d <= end:
            return d
    return pd.to_datetime(f"{day} {mon} {end.year}", format="%d %b %Y", errors="coerce")


def parse_paytm_text(text: str) -> pd.DataFrame:
    r = PAYTM_RANGE.search(text)
    if not r:
        return pd.DataFrame(columns=["date", "raw", "amount", "type", "tag", "ref", "upi_id", "account"])
    sd, sm, sy, ed, em, ey = r.groups()
    start = pd.to_datetime(f"{sd} {sm} 20{sy}", format="%d %b %Y")
    end = pd.to_datetime(f"{ed} {em} 20{ey}", format="%d %b %Y")
    acct = PAYTM_ACCT.search(text)
    account = account_label(*acct.groups()) if acct else ""
    rows, marks = [], list(PAYTM_ROW.finditer(text))
    for i, m in enumerate(marks):
        block = text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        who, amt = PAYTM_WHO.search(block), PAYTM_AMT.search(block)
        if not (who and amt):
            continue
        tag, ref, uid = PAYTM_TAG.search(block), PAYTM_REF.search(block), UPI_ID.search(block)
        value = float(amt.group(2).replace(",", ""))
        if who.group(1).startswith("Refund"):      # a refund reduces spending instead of counting as income
            kind, value = "DEBIT", -value
        else:
            kind = "CREDIT" if amt.group(1) == "+" else "DEBIT"
        rows.append((_paytm_date(m.group(1), m.group(2), start, end), who.group(2).strip(), value, kind,
                     tag.group(1) if tag else "", ref.group(1) if ref else "", uid.group(1) if uid else "", account))
    return pd.DataFrame(rows, columns=["date", "raw", "amount", "type", "tag", "ref", "upi_id", "account"])


# Fam (famapp) wallet PDF, one row per transaction:
#   "18 Dec 2026 To Magnetic Square Imfl On Shop ₹199.00 ₹0.47" then time / UPI ID / Txn ID lines.
# Money moved to/from the account holder's own name is a self-transfer (topping up the wallet).
FAM_ROW = re.compile(r"^(\d{1,2} [A-Z][a-z]{2} \d{4}) (To|From) (.+?) ₹([\d,]+(?:\.\d+)?)(?: ₹[\d,.]+| -)?\s*$", re.M)
FAM_HOLDER = re.compile(r"STATEMENT FOR STATEMENT PERIOD\s*\n(.+?)\s+\d{1,2} [A-Za-z]{3} \d{4}\s*-")
FAM_REF = re.compile(r"Txn ID:\s*(\S+)")
UPI_ID = re.compile(r"UPI ID:\s*(\S+)")


def parse_fam_text(text: str) -> pd.DataFrame:
    holder = FAM_HOLDER.search(text)
    holder = holder.group(1).strip().lower() if holder else None
    rows, marks = [], list(FAM_ROW.finditer(text))
    for i, m in enumerate(marks):
        block = text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        who, direction = m.group(3).strip(), m.group(2)
        ref, uid = FAM_REF.search(block), UPI_ID.search(block)
        typ = "SELF" if holder and who.lower() == holder else ("DEBIT" if direction == "To" else "CREDIT")
        rows.append((pd.to_datetime(m.group(1), format="%d %b %Y", errors="coerce"), who,
                     float(m.group(4).replace(",", "")), typ, direction, ref.group(1) if ref else "",
                     uid.group(1) if uid else "", "Fam wallet"))
    return pd.DataFrame(rows, columns=["date", "raw", "amount", "type", "direction", "ref", "upi_id", "account"])


# Navi PDF, one row per transaction (date has no comma and the day may be one digit):
#   "3 Dec 2026 Paid to OM PRAKASH KESHRI ₹15" then time / "UPI txn ID: ..." / bank lines.
NAVI_ROW = re.compile(r"^(\d{1,2} [A-Z][a-z]{2} \d{4}) (Paid to|Received from|Refund from|Payment to) (.+?) ₹([\d,]+(?:\.\d+)?)\s*$", re.M)
NAVI_HOLDER = re.compile(r"\A\s*(.+?)\s*\n\+91")
NAVI_BANK = re.compile(r"^([A-Za-z][A-Za-z ]*Bank[A-Za-z ]*)\s*$", re.M | re.I)
NAVI_DIGITS = re.compile(r"UPI txn ID:\s*\d+\s*-\s*(\d{2,4})")
NAVI_REF = re.compile(r"UPI txn ID:\s*(\d+)")


def parse_navi_text(text: str) -> pd.DataFrame:
    holder = NAVI_HOLDER.search(text)
    holder = holder.group(1).strip().lower() if holder else None
    rows, marks = [], list(NAVI_ROW.finditer(text))
    for i, m in enumerate(marks):
        block = text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        kind, who, value = m.group(2), m.group(3).strip(), float(m.group(4).replace(",", ""))
        ref, bank, dig = NAVI_REF.search(block), NAVI_BANK.search(block), NAVI_DIGITS.search(block)
        if holder and who.lower() == holder:
            typ = "SELF"
        elif kind == "Received from":
            typ = "CREDIT"
        else:
            typ = "DEBIT"
            value = -value if kind == "Refund from" else value     # refunds reduce spending
        rows.append((pd.to_datetime(m.group(1), format="%d %b %Y", errors="coerce"), who, value, typ,
                     ref.group(1) if ref else "", account_label(bank.group(1), dig.group(1)) if bank and dig else ""))
    return pd.DataFrame(rows, columns=["date", "raw", "amount", "type", "ref", "account"])


def _open_pdf(src, password=None):
    import pdfplumber  # imported lazily so CSV use does not need it
    try:
        return pdfplumber.open(src, password=password or None)
    except Exception as e:
        names = [type(e).__name__, str(e)] + [type(a).__name__ for a in e.args]   # pdfplumber wraps pdfminer errors
        if any("password" in n.lower() for n in names):
            raise ValueError("This PDF is password-protected. Type its password in the sidebar and it will be "
                             "tried (it is never saved)." if not password else
                             "That password did not open the PDF. Check it and try again.") from None
        raise


def load_pdf(src, password=None) -> pd.DataFrame:
    """Wallet/app statements first; falls back to table extraction for bank PDFs."""
    with _open_pdf(src, password) as pdf:
        text = "\n".join((p.extract_text(x_tolerance=1.5) or "") for p in pdf.pages)
        for source, parser in (("PhonePe", parse_phonepe_text), ("Google Pay", parse_gpay_text),
                               ("Paytm", parse_paytm_text), ("Fam", parse_fam_text),
                               ("Navi", parse_navi_text)):
            out = parser(text)
            if len(out):
                return _finalize(out, source)
        frames = []
        for p in pdf.pages:
            for t in p.extract_tables():
                if len(t) > 1:
                    cols = [str(c or "").strip() or f"col{j}" for j, c in enumerate(t[0])]
                    cols = [c if cols.index(c) == j else f"{c}_{j}" for j, c in enumerate(cols)]  # unique names
                    frames.append(pd.DataFrame(t[1:], columns=cols))
    msg = ("This PDF's layout isn't recognized yet (no transaction lines or tables with date/amount "
           "columns). Use the CSV export, or send a few anonymized lines of its text so a parser can be added.")
    if not frames:
        raise ValueError(msg)
    try:
        return _from_frame(pd.concat(frames, ignore_index=True), "Bank PDF")
    except Exception:
        raise ValueError(msg) from None


def _frame_from_rows(rows: list) -> pd.DataFrame:
    """Find the real header row (title lines may sit above it) and return the table below it."""
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    for i, r in enumerate(rows[:40]):
        cells = [str(c).strip().lower() for c in r]
        if any(c in DATE_COLS for c in cells) and any(c in AMT_COLS for c in cells):
            width = len(r)
            body = [(list(x) + [""] * width)[:width] for x in rows[i + 1:]]
            return pd.DataFrame(body, columns=[str(c).strip() or f"col{j}" for j, c in enumerate(r)])
    raise ValueError("Could not find a header row with a date and amount column. "
                     f"First rows were: {rows[:3]}")


def read_csv_smart(src) -> pd.DataFrame:
    """Read a CSV whose real header row may sit below title lines (PhonePe adds one)."""
    import csv, io
    raw = src.read() if hasattr(src, "read") else open(src, "rb").read()
    text = raw.decode("utf-8-sig", errors="replace") if isinstance(raw, bytes) else raw
    return _frame_from_rows(list(csv.reader(io.StringIO(text))))


def read_excel_smart(src) -> pd.DataFrame:
    """Same as read_csv_smart for .xlsx files (banks and Paytm offer Excel). Tries every sheet."""
    try:
        sheets = pd.read_excel(src, header=None, sheet_name=None)
    except ImportError:
        raise ValueError("Reading Excel files needs the openpyxl package: pip install openpyxl") from None
    for sheet in sheets.values():
        cells = sheet.map(lambda v: "" if pd.isna(v) else (v.strftime("%Y-%m-%d") if hasattr(v, "strftime") else str(v)))
        try:
            return _frame_from_rows(cells.values.tolist())
        except ValueError:
            continue
    raise ValueError("Could not find a transaction table with date and amount columns in this Excel file.")


def load_statement(src, password=None) -> pd.DataFrame:
    """CSV, Excel or PDF (path or uploaded file). Handles Amount+Type or separate Debit/Credit columns."""
    name = str(getattr(src, "name", src)).lower()
    if name.endswith(".pdf"):
        return load_pdf(src, password)
    return _from_frame(read_excel_smart(src) if name.endswith((".xlsx", ".xlsm")) else read_csv_smart(src))


def to_sqlite(df: pd.DataFrame, path=":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    df.to_sql("txns", conn, if_exists="replace", index=False)
    return conn


QUERIES = {
    "monthly_by_category": """
        SELECT strftime('%Y-%m', date) AS month, category, ROUND(SUM(amount), 2) AS spend
        FROM txns WHERE type = 'DEBIT' GROUP BY 1, 2 ORDER BY 1, spend DESC""",
    "weekday_vs_weekend": """
        SELECT CASE WHEN strftime('%w', date) IN ('0','6') THEN 'Weekend' ELSE 'Weekday' END AS day_type,
               COUNT(*) AS txns, ROUND(SUM(amount), 2) AS spend, ROUND(AVG(amount), 2) AS avg_txn
        FROM txns WHERE type = 'DEBIT' GROUP BY 1""",
    "top_merchants": """
        SELECT merchant, COUNT(*) AS txns, ROUND(SUM(amount), 2) AS spend
        FROM txns WHERE type = 'DEBIT' GROUP BY merchant ORDER BY spend DESC LIMIT 10""",
    "recurring": """
        SELECT merchant, COUNT(DISTINCT strftime('%Y-%m', date)) AS months,
               ROUND(AVG(amount), 2) AS avg_amount
        FROM txns WHERE type = 'DEBIT' GROUP BY merchant
        HAVING months >= 3 AND (MAX(amount) - MIN(amount)) <= 0.1 * AVG(amount)
        ORDER BY avg_amount DESC""",
    "monthly_total": """
        SELECT strftime('%Y-%m', date) AS month, ROUND(SUM(amount), 2) AS spend
        FROM txns WHERE type = 'DEBIT' GROUP BY 1 ORDER BY 1""",
}


def run(conn, name: str) -> pd.DataFrame:
    return pd.read_sql_query(QUERIES[name], conn)


def forecast_next_month(monthly: pd.Series, alpha=0.5) -> float:
    """Simple exponential smoothing over *complete* months (drops the latest, likely partial, month)."""
    s = monthly.iloc[:-1] if len(monthly) >= 3 else monthly
    level = s.iloc[0]
    for v in s.iloc[1:]:
        level = alpha * v + (1 - alpha) * level
    return round(float(level), 2)


def weekly_anomalies(df: pd.DataFrame, factor=2.0, min_amount=300) -> pd.DataFrame:
    """Flag category-weeks where spend > factor x that category's median weekly spend."""
    d = df[df["type"] == "DEBIT"].copy()
    d["week"] = pd.to_datetime(d["date"]).dt.to_period("W").astype(str)
    w = d.groupby(["category", "week"], as_index=False)["amount"].sum()
    w["usual"] = w.groupby("category")["amount"].transform("median")
    w["ratio"] = (w["amount"] / w["usual"]).round(1)
    return w[(w["ratio"] >= factor) & (w["amount"] >= min_amount)].sort_values("ratio", ascending=False)


# ---------------------------------------------------------------- multi-file + analytics
def list_statement_files(folder: str) -> list:
    """CSV/PDF files directly inside `folder` (empty list if it does not exist)."""
    import glob, os
    if not folder or not os.path.isdir(folder):
        return []
    return sorted(p for p in glob.glob(os.path.join(folder, "*")) if p.lower().endswith((".csv", ".pdf")))


def combine(frames: list) -> pd.DataFrame:
    """Merge statements from several apps/files and drop overlap duplicates.
    Rows with a UPI reference dedupe on it. Others dedupe across files only: identical payments
    inside one file (two Rs 30 chai payments the same day) are kept."""
    df = pd.concat(frames, keys=range(len(frames)), names=["_file", None]).reset_index(level=0).reset_index(drop=True)
    for col in ("ref", "tag", "source", "account"):
        if col not in df:
            df[col] = ""
        df[col] = df[col].fillna("")
    has_ref = df["ref"] != ""
    a = df[has_ref].drop_duplicates(subset=["ref"])
    b = df[~has_ref].copy()
    key = ["date", "raw", "amount", "type", "source"]
    b["_n"] = b.groupby(key + ["_file"]).cumcount()   # repeat number *within* each file
    b = b.drop_duplicates(subset=key + ["_n"]).drop(columns="_n")
    out = pd.concat([a, b], ignore_index=True).drop(columns="_file")
    return out.sort_values("date", ascending=False, kind="stable").reset_index(drop=True)


WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _debits(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["type"] == "DEBIT"]


def kpis(df: pd.DataFrame) -> dict:
    d = _debits(df)
    if d.empty:
        return {}
    dates = pd.to_datetime(df["date"])
    days = (dates.max() - dates.min()).days + 1
    by_cat = d.groupby("category")["amount"].sum().sort_values(ascending=False)
    big = d.loc[d["amount"].idxmax()]
    return {"spent": float(d["amount"].sum()), "received": float(df[df["type"] == "CREDIT"]["amount"].sum()),
            "txns": int((d["amount"] > 0).sum()), "days": int(days), "per_day": float(d["amount"].sum() / days),
            "top_category": by_cat.index[0], "top_share": float(by_cat.iloc[0] / by_cat.sum()),
            "biggest_amount": float(big["amount"]), "biggest_merchant": big["merchant"],
            "biggest_date": big["date"], "uncategorized": float((d["category"] == "Other").mean())}


def daily_spend(df: pd.DataFrame) -> pd.DataFrame:
    """Debit spend per calendar day (zero-filled) with a 7-day rolling average."""
    d = _debits(df).copy()
    d["date"] = pd.to_datetime(d["date"])
    s = d.groupby("date")["amount"].sum()
    s = s.reindex(pd.date_range(s.index.min(), s.index.max()), fill_value=0.0)
    out = s.rename("spend").rename_axis("date").reset_index()
    out["avg7"] = out["spend"].rolling(7, min_periods=1).mean()
    return out


def spend_by_period(df: pd.DataFrame):
    """Spend per category per month (or per week when the data spans a single month)."""
    d = _debits(df).copy()
    dt = pd.to_datetime(d["date"])
    if dt.dt.to_period("M").nunique() >= 2:
        d["period"], unit = dt.dt.strftime("%Y-%m"), "Month"
    else:
        d["period"], unit = (dt - pd.to_timedelta(dt.dt.weekday, unit="D")).dt.strftime("%Y-%m-%d"), "Week starting"
    g = d.groupby(["period", "category"], as_index=False)["amount"].sum().rename(columns={"amount": "spend"})
    return g, unit


def month_cumulative(df: pd.DataFrame, last: int = 3) -> pd.DataFrame:
    """Running spend through each month, for comparing this month's pace with earlier ones."""
    d = _debits(df).copy()
    dt = pd.to_datetime(d["date"])
    d["month"], d["day"] = dt.dt.strftime("%Y-%m"), dt.dt.day
    months = sorted(d["month"].unique())[-last:]
    rows = []
    for m in months:
        s = d[d["month"] == m].groupby("day")["amount"].sum()
        end = int(s.index.max()) if m == months[-1] else int(pd.Period(m).days_in_month)
        s = s.reindex(range(1, end + 1), fill_value=0.0).cumsum()
        rows += [(m, int(k), float(v)) for k, v in s.items()]
    return pd.DataFrame(rows, columns=["month", "day", "cumulative"])


def weekday_stats(df: pd.DataFrame) -> pd.DataFrame:
    d = daily_spend(df)
    d["weekday"] = d["date"].dt.day_name()
    g = d.groupby("weekday")["spend"].mean().reindex(WEEKDAYS)
    return g.rename("avg_spend").reset_index().fillna(0.0)


def calendar_heatmap(df: pd.DataFrame) -> pd.DataFrame:
    d = daily_spend(df)
    d["week"] = (d["date"] - pd.to_timedelta(d["date"].dt.weekday, unit="D")).dt.strftime("%Y-%m-%d")
    d["weekday"] = d["date"].dt.day_name()
    return d[["week", "weekday", "spend"]]


def insights(df: pd.DataFrame, names: bool = True) -> list:
    k = kpis(df)
    if not k:
        return []
    d, out = _debits(df), []
    out.append(f"{k['top_category']} is your biggest category: {k['top_share']:.0%} of everything you spent.")
    dd = daily_spend(df)
    avg = dd.groupby(dd["date"].dt.weekday >= 5)["spend"].mean()
    if True in avg.index and False in avg.index and avg[False] > 0:
        r = avg[True] / avg[False]
        if r >= 1.25:
            out.append(f"Weekends cost you about {r:.1f}x a weekday (₹{avg[True]:,.0f} vs ₹{avg[False]:,.0f} per day).")
        elif r <= 0.8:
            out.append(f"You spend less on weekends: ₹{avg[True]:,.0f} per day vs ₹{avg[False]:,.0f} on weekdays.")
    top = d.groupby("merchant")["amount"].agg(["count", "sum"]).sort_values(["count", "sum"], ascending=False)
    small = d[(d["amount"] > 0) & (d["amount"] < 100)]
    if len(small) >= 10 and d["amount"].sum() > 0 and small["amount"].sum() / d["amount"].sum() >= 0.1:
        out.append(f"{len(small)} payments under ₹100 added up to ₹{small['amount'].sum():,.0f} "
                   f"({small['amount'].sum() / d['amount'].sum():.0%} of your spending).")
    if names and len(top) and top["count"].iloc[0] >= 3:
        out.append(f"Most frequent: {top.index[0]}, {int(top['count'].iloc[0])} payments totalling ₹{top['sum'].iloc[0]:,.0f}.")
    people = d.loc[d["category"] == "People", "amount"].sum()
    if people > 0 and d["amount"].sum() > 0 and people / d["amount"].sum() >= 0.1:
        out.append(f"₹{people:,.0f} ({people / d['amount'].sum():.0%}) went to individual people rather than shops.")
    if names:
        out.append(f"Biggest single payment: ₹{k['biggest_amount']:,.0f} to {k['biggest_merchant']} on {k['biggest_date']}.")
    else:
        out.append(f"Biggest single payment: ₹{k['biggest_amount']:,.0f} on {k['biggest_date']}.")
    return out


# ---------------------------------------------------------------- your own merchant labels
def load_labels(path: str = "merchants.csv") -> pd.DataFrame:
    """merchants.csv with columns match,category. 'match' is a lowercase piece of a merchant name."""
    import os
    if not os.path.exists(path):
        return pd.DataFrame(columns=["match", "category"])
    lab = pd.read_csv(path, dtype=str).fillna("")
    lab = lab.rename(columns=str.lower)
    lab["match"] = lab["match"].str.strip().str.lower()
    return lab[(lab["match"] != "") & (lab["category"].str.strip() != "")][["match", "category"]]


def apply_labels(df: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """Your labels win over every built-in rule (self-transfers are left alone)."""
    df = df.copy()
    for _, r in labels.iterrows():
        hit = df["merchant"].str.contains(r["match"], case=False, regex=False) & (df["type"] != "SELF")
        df.loc[hit, "category"] = r["category"].strip()
    return df


def save_labels(new: pd.DataFrame, path: str = "merchants.csv") -> int:
    """Merge new (match, category) rows into the labels file; later rows replace earlier ones."""
    both = pd.concat([load_labels(path), new[["match", "category"]]], ignore_index=True)
    both = both.drop_duplicates(subset="match", keep="last")
    both.to_csv(path, index=False)
    return len(new)


# ---------------------------------------------------------------- budgets and summary
def load_budgets(path: str = "budgets.json") -> dict:
    import json, os
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            return {str(k): float(v) for k, v in json.load(fh).items()}
    except (ValueError, OSError):
        return {}


def save_budgets(budgets: dict, path: str = "budgets.json") -> None:
    import json
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({k: float(v) for k, v in budgets.items() if float(v) > 0}, fh, indent=2)


def budget_status(df: pd.DataFrame, budgets: dict, month: str = None) -> pd.DataFrame:
    """Spend vs monthly limit per category for one month (default: the latest in the data),
    with a month-end projection based on the pace so far."""
    d = _debits(df).copy()
    if d.empty or not budgets:
        return pd.DataFrame(columns=["category", "budget", "spent", "pct", "projected", "status"])
    dt = pd.to_datetime(d["date"])
    d["month"] = dt.dt.strftime("%Y-%m")
    month = month or d["month"].max()
    period = pd.Period(month)
    last_day = int(dt[d["month"] == month].dt.day.max())
    elapsed = last_day if month == d["month"].max() else period.days_in_month
    spent = d[d["month"] == month].groupby("category")["amount"].sum()
    rows = []
    for cat, limit in budgets.items():
        sp = float(spent.get(cat, 0.0))
        proj = sp / max(elapsed, 1) * period.days_in_month
        status = "over" if sp > limit else ("watch" if proj > limit or sp >= 0.8 * limit else "ok")
        rows.append((cat, float(limit), sp, sp / limit if limit else 0.0, proj, status))
    return pd.DataFrame(rows, columns=["category", "budget", "spent", "pct", "projected", "status"])


def summary_markdown(df: pd.DataFrame) -> str:
    """Publishable findings: totals, top categories and insights, with no merchant or people names."""
    k = kpis(df)
    if not k:
        return ""
    d, dates = _debits(df), pd.to_datetime(df["date"])
    by = d.groupby("category")["amount"].sum().sort_values(ascending=False)
    lines = [f"# Spending summary ({dates.min():%d %b %Y} to {dates.max():%d %b %Y})", "",
             f"- Total spent: ₹{k['spent']:,.0f} across {k['txns']} payments (₹{k['per_day']:,.0f} per day)",
             f"- Money received: ₹{k['received']:,.0f}", "", "## Top categories"]
    lines += [f"- {c}: ₹{v:,.0f} ({v / by.sum():.0%})" for c, v in by.head(5).items() if v > 0]
    lines += ["", "## Findings"] + [f"- {s}" for s in insights(df, names=False)]
    return "\n".join(lines) + "\n"


PERIOD_DAYS = {"1 month": 30, "3 months": 91, "6 months": 182, "1 year": 365}


def period_bounds(lo, hi, preset: str):
    """(start, end) dates for a one-click period, counted back from the latest transaction in the data."""
    from datetime import timedelta
    if preset in PERIOD_DAYS:
        return max(lo, hi - timedelta(days=PERIOD_DAYS[preset] - 1)), hi
    return lo, hi


def coverage_table(df: pd.DataFrame) -> pd.DataFrame:
    """What is loaded: one row per app and bank account with its first and last transaction date."""
    d = df.copy()
    d["account"] = d["account"].replace("", "Unspecified") if "account" in d else "Unspecified"
    g = d.groupby(["source", "account"]).agg(first=("date", "min"), last=("date", "max"), n=("amount", "size"))
    return g.reset_index().rename(columns={"source": "App", "account": "Account", "first": "From", "last": "To",
                                           "n": "Transactions"})
