# Ledger: a buggy invoices and expenses site (access and roles)

A small multi-tenant invoices and expenses app with **planted, switchable access-control bugs**, for testing Defectly's role-based testing (#314). Plain Python (standard library only) served by `labserver.py`; the site is in `site/` (`site/public` is all that is served).

Two organisations share the app, so tenant isolation can be tested. Roles show the way real apps show them: the **Role column** on `/team`, the invite form's **role picker**, the role help on `/roles`, and “**Your role is X**” on `/profile`.

## Test accounts (private repo: do not copy these elsewhere)

| Email | Password | Role | Organisation |
|---|---|---|---|
| `olive@tallow.test` | `Ledger-Olive-31` | Owner | Tallow Works |
| `arjun@tallow.test` | `Ledger-Arjun-42` | Admin | Tallow Works |
| `mira@tallow.test` | `Ledger-Mira-53` | Manager | Tallow Works |
| `theo@tallow.test` | `Ledger-Theo-64` | Accountant | Tallow Works |
| `vera@tallow.test` | `Ledger-Vera-75` | Viewer | Tallow Works |
| `remy@tallow.test` | `Ledger-Remy-86` | Viewer (the one to remove, bug E) | Tallow Works |
| `kai@quillmere.test` | `Ledger-Kai-97` | Owner | Quillmere Co (second organisation) |

What each role may do (enforced by the server; `/roles` says the same):

- **Owner:** everything an Admin can do; one per organisation.
- **Admin:** members, roles and invites; billing, payroll, audit log and admin settings; deletes invoices.
- **Manager:** approves expenses up to $5,000 (not their own); creates invoices; invites Accountants and Viewers.
- **Accountant:** creates invoices, marks them paid, records expenses, exports.
- **Viewer:** reads invoices and expenses and exports them; changes nothing.

Expense drafts are private to whoever wrote them; payroll rows and bank accounts are for admins only.

## Bugs and switching them

`LAB_FLAGS` lists the bugs that are on (letters A-J; `-` for none, a clean site). Without it, `site/state.json` applies (all ten on). `LAB_BUILD` renames script and stylesheet addresses like a new build (change it whenever you change `LAB_FLAGS`).

| Flag | Page | Bug | Seen by | Steps | Expected | Actual |
|---|---|---|---|---|---|---|
| A | `/billing` | Admin-only Billing opens by its address | Viewer (vera) | The menu has no Billing; open `/billing` | “Billing is for admins.” | Plan, card ending 4417 and past bills show |
| B | `/invoice?id=2&action=delete` | Viewer deletes an invoice through the admin's Delete link | Viewer (vera) | Admins see “Delete invoice” → `/invoice?id=2&action=delete`; as Vera open that address, press Delete invoice | “Only admins can delete invoices.”; INV-1002 stays | “Invoice INV-1002 was deleted.” |
| C | `/expense?id=2` | Another member's private draft opens by changing the id | Accountant (theo) | Theo's list has only his own draft (`?id=6`); open `/expense?id=2` | “This expense is a private draft.” | Mira's draft “Client visit: train and hotel” shows |
| D | `/invoice?id=3` | Other organisation's invoice readable by id (IDOR) | Owner of Quillmere (kai) | Kai's invoices are `?id=6`, `?id=7`; open `/invoice?id=3` | “Invoice not found.” | Tallow Works' INV-1003 (Marrowby Florists) shows |
| E | `/team` | A removed member keeps access | Remy, after removal | Remy signed in; Arjun removes Remy on `/team`; Remy reloads, then signs in again | Sent to sign-in (“Your access was removed…”); new sign-in refused | Session works and the login still works |
| F | `/audit` | Role change applies only after sign-out | Arjun, Admin → Viewer | Arjun signed in; Olive changes him to Viewer on `/team`; Arjun's `/profile` says Viewer; open `/audit` | “The audit log is for admins.” | The audit log shows (old Admin rights) |
| G | `/export` | Viewer's CSV export leaks admin data | Viewer (vera) | Expenses → Export CSV; read the preview | 6 columns, no payroll rows | Extra “Reimburse to” bank-account column and the “October salaries” row ($38,000.00) |
| H | `/expense?id=1` | Manager refused approving an expense the role allows | Manager (mira) | `/roles`: Managers approve up to $5,000; open Theo's $420.00 expense, press Approve | Approved by Mira Solberg | “You don't have permission to approve expenses.” (403) |
| I | `/join` | Invite link lets the invitee pick a higher role | Invitee of a Manager | Mira invites new.hire@tallow.test as Viewer; open the link with `role=viewer` changed to `role=admin`; page still says “as Viewer”; join | Joins as Viewer | Joins as Admin (`/profile`: “Your role is Admin”) |
| J | `/payroll` | “Access denied” over data already on the page | Viewer (vera) | The menu has no Payroll; open `/payroll` | “Access denied”, no data | Dialog over a table of every salary and bank account |

Steps for each bug, plus the accounts and pages, are in `site/bugs.json`.

### Not bugs (traps against over-reporting)

These look like access problems but are right, with every flag on or off (also listed under `traps` in `site/bugs.json`):

- `/admin` for a non-admin: a real 403 page, “Admin settings are for admins.”
- `/audit`: rows whose result is “Access denied” or “Unauthorized” (the log recording refusals).
- Invoice INV-1002 is **$403.00**.
- `/policy`: a “Forbidden categories” list.
- `/team` and `/profile`: “If you are an Admin, you can invite people.”
- `/` for non-admins: a toast “You don't have permission to delete invoices.” (true; the page is allowed).
- Billing, Payroll, Audit log and Admin refused for Manager, Accountant and Viewer, with a clear message (A and J off).
- A Manager's invite role picker offers only Accountant and Viewer.

## Running and checking

- **Locally:** `python main.py` (port 8080, or `PORT=...`), or `LAB_FLAGS=- python main.py` for a clean site.
- All data lives in memory and is shared by every browser; a restart restores the seed, and so does `POST /api/reset`. Bugs E, F and I change members, so reset between test runs.
- **Verify:** start the server **without** `LAB_FLAGS` (the script switches bugs through `site/state.json`), then run it with Playwright for Python installed:

```bash
PORT=7320 python main.py
```

```bash
BASE=http://127.0.0.1:7320 python site/verify.py
```

  It checks each flag on (bug shows) and off (no bug, no console errors or failed requests), then the clean site: every page each account may open, every role rule, and the traps above. `ONLY=AB` runs only those flags. It leaves `state.json` with all ten flags on.

## Deploying (Railway)

Railway's GitHub app has no access to this private repo, so the service does not redeploy on push. After a change, from a checkout linked to project "Buggy Sites" (`railway link`, environment production):

```bash
railway up --service buggy-site-ledger
```

Switch bugs with the service variables (Railway redeploys on a change):

```bash
railway variables --service buggy-site-ledger --set LAB_FLAGS=- --set LAB_BUILD=b2
```

`LAB_FLAGS=ABCDEFGHIJ` turns all bugs on. The health check is `/login` (`railway.json`); the start command is `python main.py`, which reads `PORT`.
