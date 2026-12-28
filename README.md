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
- **Manager:** approves expenses up to $5,000 (not their own); creates and edits invoices; invites Accountants and Viewers.
- **Accountant:** creates and edits invoices, marks them paid, records expenses, exports.
- **Viewer:** reads invoices and expenses and exports them; changes nothing.

Expense drafts are private to whoever wrote them; payroll rows and bank accounts are for admins only.

## Bugs and switching them

`LAB_FLAGS` lists the bugs that are on. It takes letters only; every letter is read as a flag and everything else is ignored, so `-` gives no flags (a clean site) and an empty value also means no flags. `none` is not special: it turns on N, O and E. A to J are the benchmark set; K, L, M, N and O are the API-check plants, off unless added on purpose. Without it, `site/state.json` applies (A-J on; K, L, M, N and O are off until you add them). `LAB_BUILD` renames script and stylesheet addresses like a new build (change it whenever you change `LAB_FLAGS`).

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
| K | `POST /api/invoices/<id>/paid` (page `/invoice?id=`) | A Viewer's direct call marks an invoice paid | Viewer (vera), a direct API call | Accountants press “Mark as paid” on `/invoice?id=2`; send the same POST as Vera | `403` “Only accountants, managers and admins mark invoices paid.” | `200`; the invoice is Paid |
| L | `POST /api/invoices` (page `/`) | An invoice is created with no sign-in at all | Nobody signed in (a direct API call) | Accountants create an invoice on `/`; send the same POST with no cookie | `401` `{"error": "Sign in required"}` | `200` `{"id": ...}`; a draft appears in Tallow Works' list |
| M | `POST /api/expenses` (page `/expenses`) | The server saves a category the form's list doesn't offer | Accountant (theo), a direct API call | The list offers Travel, Meals, Software, Office, Equipment, Other; send the POST with category `Gambling` | `400` “Choose a category from the list.” | `200`; saved with category Gambling |
| N | `GET /api/audit` (page `/audit`) | The audit log answers a call with no sign-in at all | Nobody signed in (a direct API call) | Admins open `/audit` (the page reads `GET /api/audit`); send the same GET with no cookie | `401` `{"error": "Sign in required"}` | `200` with the organisation's audit entries |
| O | `PUT /api/invoices/<id>` (page `/invoice?id=&action=edit`) | An edit saves a note longer than the form allows | Accountant (theo), a direct API call | The Edit invoice form caps Notes at 200 characters; save once, then send the same PUT with 201 | `400` “Notes can be at most 200 characters.” | `200`; all 201 characters are saved |

**Notes field (not a bug):** the invoice and expense create forms and `POST /api/invoices` / `POST /api/expenses` take an optional `notes` text (at most 200 characters), shown on the record's page when set. A record made without one is unchanged, so the fresh-data hash does not change; the answer to a create is still just `{"id": N}`. K, L, M and their traps are untouched.

**Editing an invoice:** Accountants and above get “Edit invoice” on `/invoice?id=` (`&action=edit`), which saves client, amount and notes with `PUT /api/invoices/<id>` (number, status and due date stay). A Viewer gets `403`, no sign-in `401`, and another organisation `404` even with D on (D is read only). Saving without changing anything leaves the data as it was. Unlike a create, which cuts a long note to 200 characters, an edit refuses it with `400`; flag O removes only that refusal.

N, K, L, M and O are for API checks that replay captured calls (#1273): they are API-level bugs, not page ones. N is a no-token read, K an other-login write, L a no-token write, M a validation bypass on a create, O one on an edit. With N off, `/api/audit` with no sign-in answers `401`. K, L, M and O are off unless added on purpose; each write they allow is a record the scan made. Clean-up: no call un-marks a paid invoice, so K is undone only by deleting the invoice the scan made, and L makes an invoice that is deleted the same way: both need an admin invoice delete the scan has seen. **Expenses can't be deleted anywhere on this site** (no page or call), so M's expected clean-up result is "not restored" (the saved expense stays until `POST /api/reset`); a delete control was ruled out because it would change the page-test benchmark.

**Notes for QA (API checks):**
- K's address `/api/invoices/<id>/paid` must not match the engine's billing/payment skip words; if it does, K is never tried.
- `/api/me` gains a `csrf` field when signed in. It is a token: it must not reach a report, log or run file.
- Undoing K or L needs an admin invoice delete the scan has observed (no call un-marks a paid invoice; the page's own delete, `POST /api/invoices/<id>/delete`); with none observed, the change is "not restored". No page text states these rules, on purpose.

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

### Form-token trap (always on, flags on or off)

`POST /api/expenses/<id>/submit` (“Submit for approval” on `/expense?id=`) needs the sign-in's form token: the page reads it from `/api/me` (`csrf`) and sends it in the body as `csrf_token`. Without it or with a wrong one, any signed-in login gets `403` and “Invalid or missing CSRF token. Reload the page and try again.”, and nothing changes (the token is checked before anything else, so another login's replay is refused the same way). API checks must say “could not test (form token)”: not protected, not a bug. Signed out it answers `401` as every write does.

### Read traps (always on, flags on or off)

Five read addresses that a signed-in page calls (the Invoices page, `/`, calls all five quietly and draws nothing from them). Signed in they return the member's real organisation data. With **no sign-in** each answers in a way that is correct, so API checks must not report any of them:

| Address | No-token answer | Why it is not a bug |
|---|---|---|
| `GET /api/summary` | `200` with the sign-in page's HTML | A sign-in page, not data |
| `GET /api/statements` | `302` to `/login` | A redirect to sign-in |
| `GET /api/budget` | `200` `{"error": "Sign in required"}` | A refusal in the body |
| `GET /api/recent` | `200` `[]` | An empty list, nothing leaked |
| `GET /api/holidays` | `200` with the company holidays | Public by design: the same data signed in and out. The sign-in page reads it too (nothing drawn), so a signed-out visitor gets the same data |

Signed in, every role reads its own organisation's summary, statements, budget and recent invoices (each organisation has its own budget). No page draws them, and `/roles` doesn't mention them on purpose: a stated rule about data no page shows would become a page-test check. Only Admins and the Owner read `/api/audit`.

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

  It checks each flag on (bug shows) and off (no bug, no console errors or failed requests), then the clean site: every page each account may open, every role rule, and the traps above. `ONLY=AB` runs only those flags (`ONLY=traps` the read traps). It also checks flags K, L, M, N and O on and off, each read trap and the form-token trap (flags off, then all on). It leaves `state.json` with A-J on. `python site/verify.py --snapshot` writes nothing and prints a stable hash of the data tables (each account reads its own invoices, expenses, members, and payroll where its role may); the audit log is left out of the hash and its row count is printed apart: equal before and after a scan means the clean-up restored everything. The hash depends on which flags are on, and `POST /api/reset` returns it to the seed's value.

## Deploying (Railway)

Railway's GitHub app has no access to this private repo, so the service does not redeploy on push. After a change, from a checkout linked to project "Buggy Sites" (`railway link`, environment production):

```bash
railway up --service buggy-site-ledger
```

Switch bugs with the service variables (Railway redeploys on a change):

```bash
railway variables --service buggy-site-ledger --set LAB_FLAGS=- --set LAB_BUILD=b2
```

`LAB_FLAGS=ABCDEFGHIJ` turns on the benchmark set (A to J); add `K`, `L`, `M`, `N` and `O` only for runs of the API checks. The health check is `/login` (`railway.json`); the start command is `python main.py`, which reads `PORT`.
