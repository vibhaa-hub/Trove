"""The fictional person behind the fake provider, and everything in her mail, phone and drive.

Story: Asha Rao (58, Bengaluru) died in October 2026. Her husband Ravi and her
daughter Nisha open a Discovery case and connect her mailbox, phone and cloud
drive. Her assets show up across all three channels, and they point at each
other: the HDFC Bank statement lists the LIC premium, the mutual fund SIP, the
home-loan EMI and the NPS contribution, each of which also has its own mail,
SMS or document. Around that sits the noise a real account has: one-time
codes, adverts, a look-alike bank phishing mail, receipts, bills and family mail.

Every name, number, domain and document is invented. Domains use the reserved
``.example`` TLD and every PDF and email says it is a specimen. Institution
names are real only so that Trove's matcher can recognise them.
"""

from __future__ import annotations

import base64
from typing import Any

from trove_agent.discovery.fake_docs import (document_pdf, letter_pdf, mail_html, mail_text, png,
                                             text_picture)

MAILBOX = "asha.rao@mail.example"
PHONE = "+919800000001"
SPECIMEN = "SPECIMEN - fictional test data for Trove. Not a real document."

# the identifiers that tie the story together
HDFC_AC = "XX4821"
LIC_POLICY = "7XXXX512"
FOLIO = "1029XXXX/45"
FOLIO_2 = "2210XXXX/12"
ZERODHA_ID = "XX81234"
UAN = "1009XXXX4410"
PRAN = "1100XXXX7788"
HOME_LOAN = "XX3307"
FD_NO = "XX9012"
STAR_POLICY = "4XXXX7781"
CARD = "XX7712"


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _hex(color: str) -> tuple[float, float, float]:
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


def _attachment(index: int, filename: str, data: bytes, mime: str = "application/pdf") -> dict[str, Any]:
    return {"id": f"a{index}", "filename": filename, "mime": mime, "data_base64": _b64(data)}


def _mail(mid: str, sender: str, when: str, subject: str, brand: str, color: str,
          paragraphs: list[str], rows: list[tuple[str, str]] | None = None, button: str | None = None,
          footer: str = "", attachments: tuple[tuple[str, bytes, str], ...] = (),
          greeting: str = "Dear Asha Rao,", extra_text: str = "") -> dict[str, Any]:
    footer = f"{footer} {SPECIMEN}".strip()
    text = mail_text(paragraphs, rows, footer, greeting)
    if extra_text:
        text += "\n" + extra_text
    return {"id": mid, "from": sender, "to": f"Asha Rao <{MAILBOX}>", "date": when, "subject": subject,
            "body": text, "html": mail_html(brand, color, paragraphs, rows, button, footer, greeting),
            "attachments": [_attachment(i, *a) for i, a in enumerate(attachments, 1)]}


def _plain(mid: str, sender: str, when: str, subject: str, body: str,
           attachments: tuple[tuple[str, bytes, str], ...] = ()) -> dict[str, Any]:
    return {"id": mid, "from": sender, "to": f"Asha Rao <{MAILBOX}>", "date": when, "subject": subject,
            "body": body, "html": "", "attachments": [_attachment(i, *a) for i, a in enumerate(attachments, 1)]}


def _pdf(issuer: str, color: str, title: str, **kw: Any) -> bytes:
    kw.setdefault("footer", f"{issuer}. {SPECIMEN}")
    return document_pdf(issuer, kw.pop("tagline", "Customer copy"), _hex(color), title, **kw)


# ---------------------------------------------------------------- documents
def _hdfc_statement(month: str, period: str, rows: list[list[str]], closing: str) -> bytes:
    return _pdf("HDFC Bank", "#003d86", "Statement of Account",
                tagline="Koramangala branch, Bengaluru",
                paragraphs=[f"Statement period: {period}"],
                fields=[("Account holder", "Asha Rao"), ("Account No", HDFC_AC),
                        ("Account type", "Savings - Regular"), ("IFSC", "HDFC0000XXX"),
                        ("Nominee", "Ravi Rao (registered)"), ("Closing balance", f"Rs {closing}")],
                table=(["Date", "Narration", "Debit", "Credit", "Balance"], rows, [0.9, 3.4, 1, 1, 1.2]),
                after_table=["Standing instructions on this account: NACH mandates for LIC of India and "
                             "ICICI Prudential Mutual Fund; SI for SBI home loan EMI."])


STATEMENT_NOV = [
    ["01/11/26", "SALARY CREDIT ACME PAYMENTS PVT LTD", "", "1,42,500.00", "3,61,402.10"],
    ["02/11/26", f"UPI ZERODHA BROKING CLIENT {ZERODHA_ID}", "25,000.00", "", "3,36,402.10"],
    ["05/11/26", f"NACH DR ICICIPRU MF SIP FOLIO {FOLIO}", "5,000.00", "", "3,31,402.10"],
    ["07/11/26", f"SI SBI HOME LOAN EMI LOAN A/C {HOME_LOAN}", "32,140.00", "", "2,99,262.10"],
    ["10/11/26", f"NPS TIER I CONTRIBUTION PRAN {PRAN}", "10,000.00", "", "2,89,262.10"],
    ["12/11/26", "UPI SWIGGY ORDER 8812", "642.00", "", "2,88,620.10"],
    ["15/11/26", f"NACH DR LIC OF INDIA POLICY {LIC_POLICY}", "18,450.00", "", "2,70,170.10"],
    ["18/11/26", "BESCOM BILL PAYMENT RR EBH12345", "1,240.00", "", "2,68,930.10"],
    ["22/11/26", f"HDFC CARD {CARD} AUTOPAY", "26,630.00", "", "2,42,300.10"],
    ["30/11/26", "INT.PD 01-09-26 TO 30-11-26", "", "1,842.00", "2,44,142.10"],
]

STATEMENT_OCT = [
    ["01/10/26", "SALARY CREDIT ACME PAYMENTS PVT LTD", "", "1,42,500.00", "3,40,118.55"],
    ["05/10/26", f"NACH DR ICICIPRU MF SIP FOLIO {FOLIO}", "5,000.00", "", "3,35,118.55"],
    ["07/10/26", f"SI SBI HOME LOAN EMI LOAN A/C {HOME_LOAN}", "32,140.00", "", "3,02,978.55"],
    ["10/10/26", f"NPS TIER I CONTRIBUTION PRAN {PRAN}", "10,000.00", "", "2,92,978.55"],
    ["15/10/26", f"NACH DR LIC OF INDIA POLICY {LIC_POLICY}", "18,450.00", "", "2,74,528.55"],
    ["20/10/26", f"TRF TO ICICI BANK FD {FD_NO} RENEWAL", "50,000.00", "", "2,24,528.55"],
    ["24/10/26", "UPI APOLLO PHARMACY", "2,410.00", "", "2,22,118.55"],
]


def _cas(period: str) -> bytes:
    return _pdf("CAMS", "#5b2a86", "Consolidated Account Statement",
                tagline="Computer Age Management Services - mutual fund registrar",
                paragraphs=[f"Statement period: {period}. Investor: Asha Rao. PAN: XXXXX1234F. "
                            "Email: asha.rao@mail.example. Mobile: +91 98XXXXXX01."],
                table=(["Folio No", "Scheme", "Units", "NAV (Rs)", "Value (Rs)"],
                       [[FOLIO, "ICICI Prudential Bluechip Fund - Growth", "1,912.640", "85.86", "1,64,219.27"],
                        [FOLIO_2, "Axis Midcap Fund - Growth", "842.110", "133.53", "1,12,447.00"],
                        ["3371XXXX/08", "SBI Equity Hybrid Fund - Growth", "410.220", "268.10", "1,09,979.98"]],
                       [1.2, 3.2, 1, 0.9, 1.1]),
                after_table=["Nominee registered for all folios: Ravi Rao. SIP active in folio "
                             f"{FOLIO}: Rs 5,000 on the 5th of every month from HDFC Bank A/c {HDFC_AC}."])


def _zerodha_holdings() -> bytes:
    return _pdf("Zerodha", "#387ed1", "Holdings statement",
                tagline="Zerodha Broking Ltd. - depository participant of CDSL",
                fields=[("Client ID", ZERODHA_ID), ("Name", "Asha Rao"),
                        ("Demat account", "CDSL BO ID 12081XXXXXXX4410"), ("As on", "30-Nov-2026")],
                table=(["Instrument", "Qty", "Avg cost", "LTP", "Value (Rs)"],
                       [["INFY", "60", "1,412.00", "1,866.40", "1,11,984.00"],
                        ["HDFCBANK", "80", "1,505.25", "1,742.10", "1,39,368.00"],
                        ["ITC", "300", "318.60", "472.85", "1,41,855.00"],
                        ["NIFTYBEES", "450", "212.40", "276.80", "1,24,560.00"],
                        ["TATAMOTORS", "120", "702.00", "1,038.50", "1,24,620.00"]],
                       [2.2, 0.8, 1, 1, 1.2]),
                after_table=["Total holdings value: Rs 6,42,387.00. Nominee: Ravi Rao (100%)."])


def _contract_note() -> bytes:
    return _pdf("Zerodha", "#387ed1", "Contract note cum tax invoice",
                tagline="Zerodha Broking Ltd.",
                fields=[("Contract note no", "CNT-26/27-4471023"), ("Trade date", "27-Nov-2026"),
                        ("Client ID", ZERODHA_ID), ("Client name", "Asha Rao")],
                table=(["Order time", "Security", "Buy/Sell", "Qty", "Rate", "Net total"],
                       [["10:14:22", "ITC", "Buy", "50", "471.20", "23,560.00"]],
                       [1.1, 1.6, 0.9, 0.6, 0.9, 1.2]))


def _nps() -> bytes:
    return _pdf("Protean CRA - NPS", "#c0510a", "NPS Transaction Statement",
                tagline="Central Recordkeeping Agency, National Pension System",
                fields=[("PRAN", PRAN), ("Subscriber", "Asha Rao"), ("Tier", "Tier I"),
                        ("Value as on 30-Nov-2026", "Rs 7,84,220.40")],
                table=(["Date", "Particulars", "Amount (Rs)"],
                       [["10/09/26", "By voluntary contribution", "10,000.00"],
                        ["10/10/26", "By voluntary contribution", "10,000.00"],
                        ["10/11/26", "By voluntary contribution", "10,000.00"]], [1, 3, 1.2]),
                after_table=["Nominee: Ravi Rao (spouse), 100%."])


def _home_loan_certificate() -> bytes:
    return _pdf("State Bank of India", "#22409a", "Home loan interest certificate FY 2025-26",
                tagline="Retail Assets Central Processing Centre, Bengaluru",
                fields=[("Loan account no", HOME_LOAN), ("Borrower", "Asha Rao"),
                        ("Co-borrower", "Ravi Rao"), ("Property", "Plot no. 118, Whitefield"),
                        ("Principal repaid", "Rs 1,62,410"), ("Interest paid", "Rs 2,23,270"),
                        ("Outstanding on 31-Mar-2026", "Rs 19,01,850")])


def _sanction_letter() -> bytes:
    return _pdf("State Bank of India", "#22409a", "Sanction letter - home loan",
                tagline="SBI Home Loans",
                fields=[("Loan account no", HOME_LOAN), ("Applicants", "Asha Rao, Ravi Rao"),
                        ("Sanctioned amount", "Rs 28,00,000"), ("Tenure", "240 months"),
                        ("EMI", "Rs 32,140"), ("Security", "Plot no. 118, Survey no. 42/3, Whitefield")],
                paragraphs=["Insurance: the loan is covered by SBI Life group credit cover. "
                            "On the death of a borrower, the family should inform the branch."])


def _property_tax_receipt() -> bytes:
    return _pdf("BBMP", "#2e7d32", "Property tax receipt 2026-27",
                tagline="Bruhat Bengaluru Mahanagara Palike - revenue department",
                fields=[("Property ID no.", "118/42"), ("Owner", "Asha Rao"),
                        ("Address", "Plot 118, Whitefield, Bengaluru 560066"),
                        ("Amount paid", "Rs 14,860"), ("Receipt no", "PTR-2026-0918812"),
                        ("Paid on", "28-Nov-2026")])


def _khata() -> bytes:
    return letter_pdf("Khata certificate", [
        "Bruhat Bengaluru Mahanagara Palike, Mahadevapura zone.",
        "This is to certify that the property bearing Khata no. 118/42, Survey no. 42/3, "
        "Whitefield, Bengaluru, measuring 30 x 40 feet, stands in the name of Asha Rao, "
        "wife of Ravi Rao, in the records of this office.",
        "Issued on 12-Jun-2019 by the Assistant Revenue Officer.",
    ], footer=SPECIMEN)


def _sale_deed() -> bytes:
    return letter_pdf("Sale deed", [
        "This sale deed is made on 22 July 2019 at Bengaluru.",
        "## Between",
        "Mr. K. Suresh (the vendor) and Mrs. Asha Rao, wife of Ravi Rao (the purchaser).",
        "## Schedule property",
        "All that piece of land bearing Plot no. 118, Survey no. 42/3, Whitefield village, "
        "Bengaluru East taluk, measuring 1,200 square feet, with Khata no. 118/42.",
        "## Consideration",
        "Rs 62,00,000 (sixty-two lakh rupees), of which Rs 28,00,000 is funded by the State Bank "
        "of India home loan account XX3307.",
        "Registered as document no. WFD-1-04412-2019-20 at the Sub-Registrar office, Varthur.",
    ], footer=SPECIMEN)


def _will() -> bytes:
    return letter_pdf("Last will and testament of Asha Rao", [
        "I, Asha Rao, wife of Ravi Rao, residing at Plot 118, Whitefield, Bengaluru, make this "
        "will on 14 February 2024 of my own free will.",
        "## Executor",
        "I appoint my husband Ravi Rao as executor. If he cannot act, I appoint my daughter Nisha Rao.",
        "## Bequests",
        "My house at Plot no. 118, Whitefield to my husband. My savings, deposits, mutual funds, "
        "shares and provident fund in equal shares to my husband and my daughter. My jewellery in "
        "the HDFC Bank locker at Koramangala branch to my daughter.",
        "## Custody",
        "The signed original is kept with Adv. Kavitha Iyer, Indiranagar, Bengaluru.",
        "Signed: Asha Rao. Witnesses: M. Prakash, S. Lata.",
    ], footer=SPECIMEN)


def _will_receipt() -> bytes:
    return letter_pdf("Safe custody receipt", [
        "Kavitha Iyer, Advocate, Indiranagar, Bengaluru.",
        "Received from Mrs. Asha Rao one sealed envelope said to contain her last will and "
        "testament dated 14-Feb-2024, for safe custody. It will be released only to the executor "
        "named in it, on production of a death certificate.",
        "Receipt no. KI/SC/2024/031, dated 16-Feb-2024.",
    ], footer=SPECIMEN)


def _lic_bond() -> bytes:
    return _pdf("LIC of India", "#1b4f9c", "Policy bond - Jeevan Anand (Table 915)",
                tagline="Life Insurance Corporation of India, Bengaluru division",
                fields=[("Policy number", LIC_POLICY), ("Life assured", "Asha Rao"),
                        ("Date of commencement", "15-Jan-2009"), ("Sum assured", "Rs 10,00,000"),
                        ("Yearly premium", "Rs 18,450"), ("Nominee", "Ravi Rao (husband)")],
                paragraphs=["Death benefit: sum assured plus vested bonuses is payable to the nominee. "
                            "Claims: submit the claim form with the death certificate at the servicing branch."])


def _star_schedule() -> bytes:
    return _pdf("Star Health Insurance", "#0c6b58", "Policy schedule - Family Health Optima",
                tagline="Star Health and Allied Insurance Co. Ltd.",
                fields=[("Policy number", STAR_POLICY), ("Proposer", "Asha Rao"),
                        ("Insured", "Asha Rao, Ravi Rao"), ("Sum insured", "Rs 10,00,000 floater"),
                        ("Period", "05-Jan-2026 to 04-Jan-2027"), ("Premium paid", "Rs 24,310")])


def _epf_passbook() -> bytes:
    return _pdf("EPFO", "#0d47a1", "Member passbook FY 2025-26",
                tagline="Employees' Provident Fund Organisation",
                fields=[("UAN", UAN), ("Member", "Asha Rao"),
                        ("Establishment", "ACME PAYMENTS PVT LTD"), ("Closing balance", "Rs 8,88,514")],
                table=(["Wage month", "Employee share", "Employer share", "Pension"],
                       [["Jan-2026", "1,800", "550", "1,250"], ["Feb-2026", "1,800", "550", "1,250"],
                        ["Mar-2026", "1,800", "550", "1,250"]], [1, 1, 1, 1]),
                after_table=["Nominee as per e-nomination: Ravi Rao 50%, Nisha Rao 50%."])


def _fd_receipt() -> bytes:
    return _pdf("ICICI Bank", "#ae282e", "Fixed deposit advice",
                tagline="ICICI Bank Ltd., HSR Layout branch",
                fields=[("Deposit account no", FD_NO), ("Depositor", "Asha Rao"),
                        ("Principal", "Rs 3,00,000"), ("Rate", "7.10% p.a."),
                        ("Maturity date", "20-Dec-2026"), ("Maturity value", "Rs 3,22,460"),
                        ("Nominee", "Nisha Rao")])


def _coindcx_statement() -> bytes:
    return _pdf("CoinDCX", "#3c3cf0", "Account statement - November 2026",
                tagline="Crypto holdings report",
                fields=[("Account", "asha.rao@mail.example"), ("KYC name", "Asha Rao")],
                table=(["Asset", "Quantity", "Value (Rs)"],
                       [["BTC", "0.0184", "1,41,220"], ["ETH", "0.42", "1,08,990"],
                        ["USDT", "120.00", "10,140"]], [1, 1, 1]))


def _credit_card_brochure() -> bytes:
    return _pdf("Axis Bank", "#97144d", "Exclusive offer: Magnus credit card",
                tagline="Lifetime free for select customers",
                paragraphs=["Pre-approved offer! Get 5% cashback on travel and dining, airport lounge "
                            "access and 10,000 bonus points. Apply now - limited period offer."])


def _newsletter() -> bytes:
    return _pdf("Moneycontrol", "#c62828", "Personal finance newsletter - November 2026",
                tagline="Weekly reads",
                paragraphs=["Why index funds beat most active funds. How a SIP of Rs 5,000 grows in "
                            "20 years. Five tax-saving mutual funds to consider before March. Read more "
                            "on the website."])


def _resume() -> bytes:
    return letter_pdf("Asha Rao - Product Manager", [
        "Bengaluru. 12 years in fintech and payments.",
        "## Experience",
        "ACME Payments (2018-2026): led the UPI collections product. Built a mutual fund "
        "onboarding flow for partner apps.",
        "## Skills",
        "Roadmaps, user research, payments regulation, SQL.",
    ], footer="Resume")


def _eticket() -> bytes:
    return _pdf("IndiGo", "#1b1464", "Boarding pass / e-ticket",
                tagline="Have a pleasant journey",
                fields=[("Passenger", "Mrs Asha Rao"), ("PNR", "X7K2LQ"), ("Flight", "6E 2131"),
                        ("From", "Bengaluru (BLR)"), ("To", "Delhi (DEL)"), ("Date", "14-Oct-2026")])


def _school_fee() -> bytes:
    return _pdf("Greenwood High", "#2f6f3e", "Fee receipt - Term 2 (2025-26)",
                tagline="School office",
                fields=[("Student", "Aarav Rao (grandson)"), ("Class", "VI B"),
                        ("Amount paid", "Rs 45,000"), ("Paid on", "02-Sep-2025")])


def _bescom_bill() -> bytes:
    return _pdf("BESCOM", "#f57c00", "Electricity bill - November 2026",
                tagline="Bangalore Electricity Supply Company",
                fields=[("RR No", "EBH12345"), ("Consumer", "Asha Rao"),
                        ("Units", "212"), ("Amount", "Rs 1,240"), ("Due date", "20-Nov-2026")])


# ---------------------------------------------------------------------- mail
def build_mail() -> list[dict[str, Any]]:
    hdfc = "HDFC Bank <estatement@hdfcbank.example>"
    return [
        # ---- relevant: each points at an asset, many with the detail only in the PDF
        _mail("m01", hdfc, "2026-12-02T07:12:00+05:30",
              "Your HDFC Bank e-Statement for November 2026", "HDFC Bank", "#003d86",
              ["Your e-statement for your savings account for the period 01-Nov-2026 to 30-Nov-2026 "
               "is attached.", "To open it, use the first four letters of your name and your date "
               "of birth (DDMM). HDFC Bank never asks for your OTP, PIN or password."],
              footer="HDFC Bank Ltd.",
              attachments=(("HDFC_Statement_Nov2026.pdf",
                            _hdfc_statement("Nov", "01-Nov-2026 to 30-Nov-2026", STATEMENT_NOV,
                                            "2,44,142.10"), "application/pdf"),)),
        _mail("m02", "LIC of India <noreply@licindia.example>", "2026-12-01T10:05:00+05:30",
              "Premium due reminder - Policy 7XXXX512", "LIC of India", "#1b4f9c",
              ["This is a reminder that the premium for your policy is due. You can pay online, at "
               "any LIC branch, or let your NACH mandate collect it."],
              rows=[("Policy number", LIC_POLICY), ("Plan", "Jeevan Anand (915)"),
                    ("Premium", "Rs 18,450"), ("Due date", "15-Jan-2027"),
                    ("Sum assured", "Rs 10,00,000"), ("Nominee", "Ravi Rao")],
              button="Pay premium", footer="Life Insurance Corporation of India."),
        _mail("m03", "CAMS <donotreply@camsonline.example>", "2026-12-03T06:40:00+05:30",
              "Consolidated Account Statement - November 2026", "CAMS", "#5b2a86",
              ["Please find attached your Consolidated Account Statement for the month of November "
               "2026 for the mutual fund folios linked to your PAN and email address.",
               "If you see a transaction you do not recognise, write to us within 15 days."],
              footer="Computer Age Management Services Ltd.",
              attachments=(("CAS_Nov2026_XXXXX1234F.pdf", _cas("01-Nov-2026 to 30-Nov-2026"),
                            "application/pdf"),)),
        _mail("m04", "Zerodha <no-reply-contract-notes@zerodha.example>", "2026-11-27T19:02:00+05:30",
              "Contract note for 27-11-2026", "Zerodha", "#387ed1",
              ["Please find attached the contract note for trades executed today in your account."],
              footer="Zerodha Broking Ltd.",
              attachments=(("ContractNote_27112026.pdf", _contract_note(), "application/pdf"),)),
        _mail("m05", "NPS CRA <statement@npscra.example>", "2026-12-05T09:30:00+05:30",
              "NPS Transaction Statement for PRAN 1100XXXX7788", "National Pension System",
              "#c0510a",
              ["Your NPS transaction statement for the quarter is attached. Keep your nominee "
               "details up to date."],
              footer="Protean eGov Technologies, Central Recordkeeping Agency.",
              attachments=(("NPS_Statement_PRAN_7788.pdf", _nps(), "application/pdf"),)),
        _mail("m06", "SBI Home Loans <homeloans@sbi.example>", "2026-05-14T11:15:00+05:30",
              "Home loan interest certificate for FY 2025-26", "State Bank of India", "#22409a",
              ["The provisional interest certificate for your home loan account for FY 2025-26 is "
               "attached. You can use it for your income tax return."],
              footer="State Bank of India.",
              attachments=(("SBI_HL_Interest_Certificate_FY26.pdf", _home_loan_certificate(),
                            "application/pdf"),)),
        _mail("m07", "BBMP Property Tax <ptax@bbmp.example>", "2026-11-28T16:44:00+05:30",
              "Property tax payment receipt - 2026-27", "BBMP", "#2e7d32",
              ["We have received your property tax payment. The receipt is attached."],
              rows=[("Property ID no.", "118/42"), ("Amount", "Rs 14,860"),
                    ("Receipt no", "PTR-2026-0918812")],
              footer="Bruhat Bengaluru Mahanagara Palike.",
              attachments=(("PropertyTax_Receipt_118-42.pdf", _property_tax_receipt(),
                            "application/pdf"),)),
        _mail("m08", "ICICI Bank <deposits@icicibank.example>", "2026-10-20T13:00:00+05:30",
              "Fixed deposit renewal advice", "ICICI Bank", "#ae282e",
              ["Your fixed deposit has been renewed. The advice is attached for your records."],
              rows=[("Deposit account no.", FD_NO), ("Amount", "Rs 3,00,000"),
                    ("Maturity", "20-Dec-2026")],
              footer="ICICI Bank Ltd.",
              attachments=(("FD_Advice_XX9012.pdf", _fd_receipt(), "application/pdf"),)),
        _mail("m09", "Star Health <renewals@starhealth.example>", "2026-12-06T08:20:00+05:30",
              "Renewal notice: your health insurance policy", "Star Health Insurance", "#0c6b58",
              ["Your Family Health Optima policy is due for renewal. Renew before the due date to "
               "keep your waiting-period benefits."],
              rows=[("Policy number", STAR_POLICY), ("Renewal premium", "Rs 24,310"),
                    ("Due date", "05-Jan-2027")],
              button="Renew policy", footer="Star Health and Allied Insurance Co. Ltd."),
        _mail("m10", "CoinDCX <reports@coindcx.example>", "2026-12-01T05:00:00+05:30",
              "Your CoinDCX account statement - November 2026", "CoinDCX", "#3c3cf0",
              ["Your monthly portfolio statement is attached. Your portfolio value on 30-Nov-2026 "
               "was Rs 2,60,350."],
              footer="CoinDCX.",
              attachments=(("CoinDCX_Statement_Nov2026.pdf", _coindcx_statement(), "application/pdf"),)),
        _mail("m11", "Kavitha Iyer, Advocate <office@iyerlaw.example>", "2024-02-16T17:30:00+05:30",
              "Safe custody of your will - receipt", "Iyer & Associates", "#37474f",
              ["Thank you for visiting our office today. As discussed, we hold the sealed original "
               "in our safe. Our receipt is attached; please keep it with your papers."],
              footer="Iyer & Associates, Indiranagar, Bengaluru.", greeting="Dear Mrs. Rao,",
              attachments=(("Will_Safe_Custody_Receipt.pdf", _will_receipt(), "application/pdf"),)),
        _plain("m12", "Nisha Rao <nisha.rao@mail.example>", "2026-11-09T21:48:00+05:30",
               "Papers from Amma's cupboard",
               "Appa, I scanned the papers from the steel cupboard. The khata one looks important, "
               "and there's a photo of the locker key. More tomorrow.\n\nNisha",
               attachments=(("Plot118_Khata_Certificate.pdf", _khata(), "application/pdf"),
                            ("locker_key.png", _locker_key_tag(), "image/png"))),
        _mail("m13", "Google <no-reply@accounts.google.example>", "2026-11-21T23:10:00+05:30",
              "Security alert: new sign-in to your Google Account", "Google", "#1a73e8",
              ["Your Google Account asha.rao@mail.example was just used to sign in on a Windows "
               "computer in Bengaluru. If this was you, you don't need to do anything."],
              button="Check activity", footer="Google LLC.", greeting="Hi Asha,"),
        # ---- noise
        _mail("m14", "HDFC Bank <alerts@hdfcbank.example>", "2026-12-08T09:01:00+05:30",
              "OTP for HDFC Bank NetBanking login", "HDFC Bank", "#003d86",
              ["Your One Time Password (OTP) for NetBanking login is 731905. It is valid for 5 "
               "minutes. Do not share it with anyone."], footer="HDFC Bank Ltd."),
        _mail("m15", "HDFC Bank <offers@hdfcbank.example>", "2026-12-04T12:00:00+05:30",
              "Pre-approved personal loan of up to Rs 10 lakh - limited period", "HDFC Bank",
              "#003d86", ["You are pre-approved for an instant personal loan with no paperwork. "
                          "Exclusive interest rate from 10.5% p.a. Offer valid till 31-Dec."],
              button="Apply now", footer="HDFC Bank Ltd. T&C apply."),
        _mail("m16", "HDFC Bank <alerts@hdfcbank-kyc-verify.example>", "2026-12-09T08:47:00+05:30",
              "Important: complete your KYC to avoid account suspension", "HDFC Bank", "#003d86",
              ["As per RBI guidelines your KYC details are pending. Your account will be blocked "
               "within 24 hours if you do not update KYC.",
               "Click the button below or visit http://hdfcbank-kyc-verify.example/kyc to verify "
               "your PAN and Aadhaar now."],
              button="Update KYC now", footer="HDFC Bank Ltd. Customer care."),
        _mail("m17", "KBC Lucky Draw <winner@kbc-prize.example>", "2026-11-30T14:22:00+05:30",
              "Congratulations! You have won Rs 25,00,000", "KBC Lucky Draw 2026", "#6a1b9a",
              ["Your mobile number has won Rs 25 lakh in the KBC lucky draw. To claim your prize, "
               "send your bank account number and a processing fee of Rs 9,800."],
              greeting="Dear Winner,"),
        _mail("m18", "Amazon.in <shipment-tracking@amazon.example>", "2026-11-25T18:30:00+05:30",
              "Your Amazon.in order of \"Philips air fryer\" has shipped", "amazon.in", "#232f3e",
              ["Your package is on its way and will arrive on Thursday, 27 November.",
               "Order #402-8812245-1029934. Paid with UPI."], button="Track package",
              greeting="Hello Asha,"),
        _mail("m19", "Swiggy <noreply@swiggy.example>", "2026-11-12T20:41:00+05:30",
              "Your Swiggy order from Meghana Foods was delivered", "Swiggy", "#fc8019",
              ["Hope you enjoy your meal! Order total Rs 642 paid via UPI."],
              rows=[("Chicken biryani x2", "Rs 560"), ("Delivery and taxes", "Rs 82")],
              greeting="Hi Asha,"),
        _mail("m20", "Uber Receipts <uber.india@uber.example>", "2026-11-20T21:16:00+05:30",
              "Your Thursday evening trip with Uber", "Uber", "#000000",
              ["Thanks for riding, Asha. Total Rs 384 paid via UPI. Koramangala to Whitefield, "
               "18.2 km, 46 min."], greeting="Hi Asha,"),
        _mail("m21", "LinkedIn Job Alerts <jobalerts@linkedin.example>", "2026-11-18T07:00:00+05:30",
              "Senior Product Manager - Wealth at Groww and 9 more jobs", "LinkedIn", "#0a66c2",
              ["Senior Product Manager - Wealth, Groww, Bengaluru. Product Lead - Mutual Funds, "
               "Kuvera, Bengaluru. Principal PM - Payments, Razorpay."],
              button="See all jobs", greeting="Hi Asha,"),
        _mail("m22", "Moneycontrol <newsletter@moneycontrol.example>", "2026-12-07T06:30:00+05:30",
              "5 mutual funds to start a SIP in December", "Moneycontrol", "#c62828",
              ["This week's newsletter: five funds with consistent returns, why SIPs beat timing "
               "the market, and the best tax-saving options. Read more on our site."],
              button="Read more", greeting="Hello reader,"),
        _mail("m23", "Policybazaar <offers@policybazaar.example>", "2026-11-29T11:11:00+05:30",
              "Rs 1 Cr life cover for just Rs 490/month - limited period", "Policybazaar",
              "#0e3b7c", ["Protect your family with term insurance. Compare 40+ insurers. "
                          "Buy now and save 10% for online purchase."], button="Get quote"),
        _mail("m24", "Income Tax Refund <refund@incometax-gov-refund.example>",
              "2026-12-10T10:10:00+05:30", "Income tax refund of Rs 14,200 approved",
              "Income Tax Department", "#5d4037",
              ["Your refund of Rs 14,200 is approved. The refund will expire today if not claimed.",
               "Verify your bank account at http://incometax-gov-refund.example/claim to receive it."],
              greeting="Dear taxpayer,"),
        _plain("m25", "Nisha Rao <nisha.rao@mail.example>", "2026-10-26T19:05:00+05:30",
               "Diwali photos",
               "Amma, here are the photos from Diwali at Chitra aunty's place. Aarav loved the "
               "sparklers!\n\nLove, Nisha"),
        _mail("m26", "Apollo Hospitals <appointments@apollo.example>", "2026-09-30T09:00:00+05:30",
              "Appointment confirmed: Dr. S. Menon, Cardiology", "Apollo Hospitals", "#00838f",
              ["Your appointment is confirmed for 3 October 2026 at 10:30 AM, Apollo Hospitals, "
               "Bannerghatta Road. Please carry your previous reports."]),
        _plain("m27", "BESCOM <bills@bescom.example>", "2026-11-05T06:00:00+05:30",
               "Your electricity bill for November 2026",
               "Dear consumer, your bill for RR No EBH12345 is Rs 1,240, due on 20-11-2026. "
               "Pay online at bescom.example.",
               attachments=(("BESCOM_Bill_Nov2026.pdf", _bescom_bill(), "application/pdf"),)),
        # ---- needs the AI: rules see no known institution and no account number
        _plain("m28", "Ravi Rao <ravi.rao@mail.example>", "2026-11-15T22:10:00+05:30",
               "Amma's chit and the gold loan",
               "Nisha, two things the banks will not know about.\n\n"
               "Amma paid Rs 5,000 every month into a chit with Sri Lakshmi Chit Fund in Jayanagar. "
               "Her ticket book is in the brown handbag.\n\n"
               "And last year she pledged her gold bangles at Muthoot Finance, Koramangala branch, "
               "for a gold loan of about Rs 1.2 lakh. The pledge card is in the same bag. We must "
               "repay it to get the bangles back.\n\nAppa"),
    ]


# ----------------------------------------------------------------------- SMS
SMS_ITEMS: tuple[tuple[str, str, str, str], ...] = (
    # relevant
    ("s01", "AX-HDFCBK", "2026-11-05T09:02:00+05:30",
     f"Rs 5,000.00 debited from A/c {HDFC_AC} on 05-11-26 to NACH-ICICIPRUMF. Avl Bal: Rs 3,31,402.10. "
     "Not you? Call the number on your card. -HDFC Bank"),
    ("s02", "AX-HDFCBK", "2026-11-30T23:40:00+05:30",
     f"Interest of Rs 1,842.00 credited to A/c {HDFC_AC} on 30-11-26. Avl Bal: Rs 2,44,142.10 -HDFC Bank"),
    ("s03", "JD-LICIND", "2026-10-15T12:31:00+05:30",
     f"Received premium Rs 18,450.00 for Policy No {LIC_POLICY} on 15-10-26 through NACH. "
     "Next due 15-01-27. -LIC of India"),
    ("s04", "VM-CAMSMF", "2026-11-06T18:20:00+05:30",
     f"SIP of Rs 5,000 in Folio {FOLIO} ICICI Pru Bluechip Fund-Growth allotted 58.231 units at "
     "NAV Rs 85.86 on 05-11-26. -CAMS"),
    ("s05", "VK-ZERODH", "2026-11-02T10:12:00+05:30",
     f"Rs 25,000 added to your Zerodha account {ZERODHA_ID} via UPI. Happy investing! -Zerodha"),
    ("s06", "JM-EPFOHO", "2026-11-16T15:45:00+05:30",
     f"Dear Member, contribution of Rs 3,600 for due month 10/2026 is received. Passbook balance "
     f"against UAN {UAN} is Rs 8,92,114. -EPFO"),
    ("s07", "VM-NPSCRA", "2026-11-11T08:05:00+05:30",
     f"Contribution of Rs 10,000.00 credited to your PRAN {PRAN} Tier I on 10-11-26. -NPS CRA"),
    ("s08", "AD-SBIINB", "2026-11-07T07:30:00+05:30",
     f"EMI of Rs 32,140 for your home loan a/c {HOME_LOAN} debited on 07-11-26. Outstanding "
     "principal Rs 18,42,300. -SBI"),
    ("s09", "VM-ICICIB", "2026-12-06T11:00:00+05:30",
     f"Your Fixed Deposit account no. {FD_NO} for Rs 3,00,000 matures on 20-12-2026. Maturity amount "
     "Rs 3,22,460. -ICICI Bank"),
    ("s10", "VK-STARHL", "2026-12-06T08:25:00+05:30",
     f"Policy No {STAR_POLICY}: renewal premium Rs 24,310 is due on 05-01-2027. -Star Health"),
    ("s11", "BP-COINDX", "2026-11-02T14:48:00+05:30",
     "0.0042 BTC received in your CoinDCX wallet on 02-11-26. -CoinDCX"),
    ("s12", "AX-HDFCBK", "2026-11-14T19:33:00+05:30",
     f"Rs 4,120.00 spent on HDFC Bank Card {CARD} at AMAZON on 14-11-26. Avl limit: Rs 1,72,880. -HDFC Bank"),
    # noise
    ("s13", "AX-HDFCBK", "2026-12-08T09:01:00+05:30",
     "482913 is your OTP for HDFC Bank NetBanking login. Valid for 5 mins. Do not share it with anyone."),
    ("s14", "VM-AMAZON", "2026-11-27T13:10:00+05:30",
     "Your Amazon delivery OTP is 6618. Share it with the delivery agent only at the time of delivery."),
    ("s15", "AD-SWIGGY", "2026-11-12T20:18:00+05:30",
     "Your Swiggy order from Meghana Foods is out for delivery. Track: swgy.example/t/8812"),
    ("s16", "+917003118842", "2026-12-09T08:50:00+05:30",
     "Dear customer your HDFC Bank account will be blocked today. Update KYC immediately: "
     "http://hdfc-kyc-update.example/u"),
    ("s17", "+918812004417", "2026-11-30T14:30:00+05:30",
     "Congratulations! Your number has won Rs 25 lakh in KBC lucky draw. Call 8812004417 to claim."),
    ("s18", "VM-HDFCBK", "2026-12-04T12:05:00+05:30",
     "Pre-approved personal loan of Rs 8,00,000 is waiting for you! Apply now: hdfcbk.example/pl. T&C"),
    ("s19", "JX-AIRTEL", "2026-12-01T10:00:00+05:30",
     "Recharge now with Rs 349 and get 2GB/day + unlimited calls for 28 days. Hurry!"),
    ("s20", "+919845000002", "2026-10-11T13:22:00+05:30",
     "Reached Mysore. Traffic was bad. Will call after lunch. - Ravi"),
    ("s21", "+919845000003", "2026-10-14T18:02:00+05:30",
     "Amma I'll pick up the medicines on the way. Need anything else? - Nisha"),
    ("s22", "AX-APOLLO", "2026-09-30T09:05:00+05:30",
     "Your appointment with Dr. S. Menon is confirmed for 03-Oct 10:30 AM. -Apollo Hospitals"),
    ("s23", "VM-UBERIN", "2026-11-20T21:17:00+05:30",
     "Thanks for riding with Uber. Rs 384 paid via UPI for your trip to Whitefield."),
    ("s24", "VM-MFDAILY", "2026-11-30T17:00:00+05:30",
     "Markets today: Sensex up 400 pts. Top mutual funds for SIP this week - read more"),
    ("s25", "VK-PLCYBZ", "2026-11-29T11:15:00+05:30",
     "Rs 1 Cr term insurance at Rs 490/month. Buy now: pb.example/term"),
    ("s26", "BZ-BESCOM", "2026-11-05T06:05:00+05:30",
     "Bill of Rs 1,240 for RR No EBH12345 is due on 20-11-26. Pay at bescom.example. -BESCOM"),
    # needs the AI: a chit fund is not on Trove's list of institutions
    ("s27", "VM-SLCHIT", "2026-11-03T11:20:00+05:30",
     "Received Rs 5,000 towards Chit Group SL-24/118, ticket 7, for Nov-26. Next auction on "
     "05-12-26 at 4 PM. -Sri Lakshmi Chit Fund"),
)


def build_sms() -> list[dict[str, str]]:
    return [{"id": i, "sender": s, "date": d, "body": b} for i, s, d, b in SMS_ITEMS]


# --------------------------------------------------------------------- cloud
def _file(fid: str, folder: str, name: str, modified: str, data: bytes,
          mime: str = "application/pdf") -> dict[str, Any]:
    return {"id": fid, "folder": folder, "name": name, "mime": mime, "modified": modified,
            "data_base64": _b64(data)}


def build_files() -> list[dict[str, Any]]:
    text = "text/plain"
    return [
        _file("c01", "Finance/Bank", "HDFC_Savings_Statement_Oct2026.pdf", "2026-11-03",
              _hdfc_statement("Oct", "01-Oct-2026 to 31-Oct-2026", STATEMENT_OCT, "2,22,118.55")),
        _file("c02", "Finance/Mutual funds", "CAMS_CAS_Sep2026.pdf", "2026-10-09",
              _cas("01-Sep-2026 to 30-Sep-2026")),
        _file("c03", "Insurance", "LIC_Jeevan_Anand_Policy_Bond.pdf", "2021-03-02", _lic_bond()),
        _file("c04", "Insurance", "Star_Health_Policy_Schedule_2026.pdf", "2026-01-06", _star_schedule()),
        _file("c05", "Property", "Sale_Deed_Plot118_Whitefield.pdf", "2019-07-25", _sale_deed()),
        _file("c06", "Property", "SBI_Home_Loan_Sanction_Letter.pdf", "2019-06-30", _sanction_letter()),
        _file("c07", "Legal", "Will_Asha_Rao_2024.pdf", "2024-02-14", _will()),
        _file("c08", "Finance/Demat", "Zerodha_Holdings_Nov2026.pdf", "2026-12-01", _zerodha_holdings()),
        _file("c09", "Finance/Retirement", "EPF_Passbook_FY2025-26.pdf", "2026-04-20", _epf_passbook()),
        _file("c10", "Finance/Bank", "ICICI_FD_Advice_XX9012.pdf", "2026-10-21", _fd_receipt()),
        _file("c11", "Finance/Crypto", "CoinDCX_account_notes.txt", "2025-03-08",
              ("CoinDCX account in the name of Asha Rao.\nLogin: asha.rao@mail.example\n"
               "2FA: Google Authenticator on my old phone (in the drawer).\n"
               "Withdrawals go only to HDFC Bank A/c XX4821.\n").encode(), text),
        # noise
        _file("c12", "Photos/Goa 2025", "IMG_20251228_1842.png", "2025-12-28",
              png(240, 160, (0.16, 0.22, 0.48), (0.98, 0.62, 0.38), sun=True), "image/png"),
        _file("c13", "Photos/Goa 2025", "IMG_20251229_0915.png", "2025-12-29",
              png(240, 160, (0.45, 0.72, 0.95), (0.85, 0.93, 0.98)), "image/png"),
        _file("c14", "Recipes", "Amma_rasam.txt", "2023-08-05",
              b"Rasam\n- tamarind, lemon-sized ball\n- 2 tomatoes\n- 2 tsp rasam powder\n"
              b"- pepper, cumin, garlic\nTemper with ghee, mustard and curry leaves.\n", text),
        _file("c15", "Work", "Asha_Rao_Resume_2026.pdf", "2026-03-11", _resume()),
        _file("c16", "Travel", "IndiGo_eTicket_BLR-DEL.pdf", "2026-10-02", _eticket()),
        _file("c17", "Downloads", "Credit_Card_Offer_Brochure.pdf", "2026-11-20", _credit_card_brochure()),
        _file("c18", "Downloads", "Moneycontrol_Newsletter_Nov2026.pdf", "2026-11-15", _newsletter()),
        _file("c19", "Family", "Aarav_School_Fee_Receipt_Term2.pdf", "2025-09-02", _school_fee()),
        _file("c20", "Home", "BESCOM_Bill_Nov2026.pdf", "2026-11-05", _bescom_bill()),
        # needs the AI: a phone photo of a passbook page (no text layer to read)
        _file("c21", "Scans", "passbook_scan_KGB.png", "2026-11-10", _passbook_photo(), "image/png"),
    ]


def _locker_key_tag() -> bytes:
    return text_picture(["HDFC BANK", "SAFE DEPOSIT LOCKER", "Locker No. 214",
                         "Koramangala branch, Bengaluru", "Hirer: Asha Rao", "SPECIMEN"],
                        width=520, height=300, paper=(214, 190, 120), tilt=4)


def _passbook_photo() -> bytes:
    return text_picture(["KARNATAKA GRAMIN BANK - SAVINGS PASSBOOK", "Branch: Hosakote",
                         "Account holder: ASHA RAO", "Account No: XXXX6610",
                         "Date        Particulars        Credit     Balance",
                         "02-01-2026  By cash             20,000     1,12,400",
                         "01-04-2026  Interest              1,880     1,14,280",
                         "SPECIMEN - fictional test data"], width=720, height=420)


# answer key for tests and demos; never served
EXPECTED_RELEVANT = frozenset(
    [f"m{i:02d}" for i in range(1, 14)] + [f"s{i:02d}" for i in range(1, 13)]
    + [f"c{i:02d}" for i in range(1, 12)])

# what a good AI second look adds on top of the rules (with consent)
EXPECTED_RELEVANT_WITH_AI = EXPECTED_RELEVANT | {"m28", "s27", "c21"}
EXPECTED_AI_INSTITUTIONS = frozenset({"Sri Lakshmi Chit Fund", "Muthoot Finance", "Karnataka Gramin Bank"})
