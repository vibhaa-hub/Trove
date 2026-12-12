# Quick start

Everything runs on your own computer. All data is fictional.
For the full documents (architecture, operating guide, privacy, tests, security, API,
decisions), see [docs/README.md](docs/README.md).

## 1. One-time setup

You need **Python 3.10+** and **Node.js 18+**. In PowerShell, in the `Trove` folder:

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
```

Run `npm --prefix frontend run build` again whenever the frontend code changes.

## 2. Run the demo

```powershell
.\venv\Scripts\python.exe -m trove_agent demo --reset
.\venv\Scripts\python.exe -m trove_agent --db demo.db
```

Open **http://127.0.0.1:8000** and sign in as the owner:

| Email | Password |
|---|---|
| `asha@demo.test` | `Demo-Owner-Pass-2026` |

All other logins (nominees, reviewer) and scenarios to try are in **`demo-logins.txt`**.

Press `Ctrl+C` to stop.

## 3. Try the fake mail, SMS and cloud scan (optional)

Open a **second** terminal and leave it running:

```powershell
.\venv\Scripts\python.exe -m trove_agent fake-provider
```

**See or add items:** open http://127.0.0.1:8025/ui. It has three tabs: Mailbox, SMS and
Cloud drive. Click an email to read it like a mail client; click a PDF attachment or a drive
file to preview it. Use **+ New** to add your own email (with attachments), SMS or file.
Items you add have a green edge and stay after a restart (saved in `.trove-local/`). Use
**Remove items I added** to go back to the built-in items.

**Scan them in Trove:** open the **Discovery** case → **2 · Add sources** tab → **Fake mail,
SMS and cloud provider** → **Scan mail, SMS and cloud**. With the built-in items it keeps
36 of 76 (13 emails, 12 SMS, 11 files) and lists why the rest were skipped. Then open
**3 · Leads**: each account (HDFC Bank \*\*\*4821, LIC \*\*\*X512, the SBI home loan...) is one
lead with evidence from mail, SMS and drive together. "Paid from" and "Pays for" show which
account pays which premium, SIP or EMI.

## 4. Try the AI help (optional, needs a Mistral key)

Put `MISTRAL_API_KEY=...` in `.env` and restart Trove. In **2 · Add sources**, tick
**Use Mistral AI for the hard cases**, then scan again. Trove now keeps 39 items: the AI
also finds a chit fund, a gold loan and a photographed passbook that the rules miss. These
leads have an **AI** badge and a **Check it exists** badge. In **3 · Leads**, use **Letter**
to draft a claim letter and **Write summary** for a short update for the family. Without the
tick box (or without a key) Trove uses its rules and templates only.

## Other pages

| Page | Address |
|---|---|
| Owner | http://127.0.0.1:8000/ |
| Nominee | http://127.0.0.1:8000/nominee |
| Reviewer | http://127.0.0.1:8000/reviewer |

Use a private browser window for each nominee.

## Run the tests

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests
npm --prefix frontend test
```

## Common problems

| Problem | Fix |
|---|---|
| Page says "Trove UI is not built" | Run `npm --prefix frontend run build` |
| "Fake provider is not running" | Start `python -m trove_agent fake-provider` in another terminal |
| `missing or wrong token` when opening the fake provider in a browser | Open http://127.0.0.1:8025/ui instead. Trove doesn't need the token from you |
| Authenticator code needed | `.\venv\Scripts\python.exe -m trove_agent totp <SETUP KEY>` (keys are in `demo-logins.txt`) |
| Want a clean start | `.\venv\Scripts\python.exe -m trove_agent demo --reset` |

For everything else (production, security, architecture, API) see [README.md](README.md).
