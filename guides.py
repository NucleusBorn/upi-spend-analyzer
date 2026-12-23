"""Where to download a statement from each bank or app.

Steps come from the banks' and apps' public help pages (checked December 2026). Menu names can differ
between app versions, so the app tells people to expect small differences.
Placeholders: {period} (for example "last 6 months"), {start} and {end} (dates to enter).
"""

GENERIC_NOTE = "Menu names can differ slightly between app versions."

GUIDES = {
    "SBI (YONO or net banking)": {
        "steps": [
            "Log in to the YONO SBI app, or to onlinesbi.sbi on a computer.",
            "Open Accounts and choose the account you want.",
            "Open Account Statement (some versions call it View/Download Statement).",
            "Choose the period: {period}, or a custom range from {start} to {end}.",
            "Download it as a PDF (Excel also works) and save the file.",
        ],
        "note": "SBI statement files can be password-protected. If yours asks for one, type it in the sidebar's "
                "PDF password box. Bank PDFs are read on a best-effort basis, so check the totals afterwards.",
    },
    "HDFC Bank": {
        "steps": [
            "Log in to the HDFC Bank app and tap Statement on the home screen.",
            "Tap Get Statement.",
            "Choose a preset period or a custom range: {start} to {end}.",
            "Tap Download.",
        ],
        "note": "Bank PDFs are read on a best-effort basis, so check the totals afterwards.",
    },
    "ICICI Bank": {
        "steps": [
            "Log in to ICICI net banking.",
            "Go to Bank Accounts, then choose the account and the period ({start} to {end}).",
            "Select View detailed statements.",
            "Download it as PDF or Excel.",
        ],
        "note": GENERIC_NOTE + " Bank PDFs are read on a best-effort basis.",
    },
    "Axis Bank": {
        "steps": [
            "Open the Axis Mobile app and log in.",
            "Go to Accounts, then Statements.",
            "Choose the date range: {start} to {end}.",
            "Download the statement.",
        ],
        "note": GENERIC_NOTE + " Bank PDFs are read on a best-effort basis.",
    },
    "Another bank": {
        "steps": [
            "Log in to your bank's net banking site or mobile app.",
            "Go to Accounts, then Statements (or Account Statement).",
            "Pick the account and the period: {start} to {end}.",
            "Choose PDF, or Excel/CSV if offered, and download it.",
        ],
        "note": "Banks name their menus differently. Bank PDFs are read on a best-effort basis.",
    },
    "PhonePe": {
        "steps": [
            "Open PhonePe and tap History on the home screen.",
            "Tap Download Statement (top left).",
            "Select the months or financial year that cover {start} to {end}.",
            "Tap Proceed, then save the file.",
        ],
        "note": "PhonePe lets you pick whole months or a financial year, so choose a little wider than you need.",
    },
    "Google Pay": {
        "steps": [
            "Open Google Pay and scroll to See transaction history.",
            "Tap it, then look for the option to get a PDF or e-statement.",
            "Choose the period: {start} to {end}.",
            "Save the PDF.",
        ],
        "note": "Google Pay only lists payments made through Google Pay, not all your bank's UPI payments.",
    },
    "Paytm": {
        "steps": [
            "Open Paytm and go to Balance & History.",
            "In Payment History, tap the download icon (or the three dots, then Download UPI Statement).",
            "Choose {period}, a custom range ({start} to {end}) or a financial year.",
            "Pick PDF, tap Request, and download it when it is ready.",
        ],
        "note": GENERIC_NOTE,
    },
    "Fam": {
        "steps": [
            "Open the Fam app and find your transaction history or statement option.",
            "Choose the period: {start} to {end}.",
            "Download the PDF.",
        ],
        "note": "I have not confirmed the exact menu names for this app.",
    },
    "Navi": {
        "steps": [
            "Open the Navi app and find your transaction history or statement option.",
            "Choose the period: {start} to {end}.",
            "Download the PDF.",
        ],
        "note": "I have not confirmed the exact menu names for this app.",
    },
}
