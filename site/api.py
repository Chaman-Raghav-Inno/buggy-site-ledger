"""Ledger API: a small multi-tenant invoices and expenses app with five roles (Owner, Admin, Manager,
Accountant, Viewer) in one organisation and a second organisation for tenant isolation.

Every access and input rule is enforced here; flags A-J, K, L, M, N and O each break one rule (see README). One store is shared by
every session; it is seeded deterministically and POST /api/reset puts it back."""
import json
import re
import secrets
import threading
import time

ORGS = {"tallow": "Tallow Works", "quill": "Quillmere Co"}
RANK = {"viewer": 1, "accountant": 2, "manager": 3, "admin": 4, "owner": 5}
ROLE_NAMES = {"owner": "Owner", "admin": "Admin", "manager": "Manager", "accountant": "Accountant", "viewer": "Viewer"}
ROLE_HELP = {
    "owner": "Everything an Admin can do. There is one Owner per organisation.",
    "admin": "Manages members, roles and invites; sees billing, payroll and the audit log; deletes invoices.",
    "manager": "Approves expenses up to $5,000, creates and edits invoices and invites Accountants and Viewers.",
    "accountant": "Creates and edits invoices, marks them paid, records expenses and exports them.",
    "viewer": "Reads invoices and expenses and exports them. Can't change anything.",
}
INVITE_ROLES = {"owner": ["admin", "manager", "accountant", "viewer"], "admin": ["admin", "manager", "accountant", "viewer"],
                "manager": ["accountant", "viewer"]}
MANAGER_LIMIT = 500000  # cents
NOTES_LIMIT = 200  # the longest note a form takes
CATEGORIES = ["Travel", "Meals", "Software", "Office", "Equipment", "Other"]  # the Record an expense form offers

# email, id, name, org, role, password, salary (cents / month), reimbursement account
_SEED_USERS = [
    ("olive@tallow.test", "olive", "Olive Brandt", "tallow", "owner", "Ledger-Olive-31", 940000, "0042-7731-1180"),
    ("arjun@tallow.test", "arjun", "Arjun Mehra", "tallow", "admin", "Ledger-Arjun-42", 780000, "0042-7731-2291"),
    ("mira@tallow.test", "mira", "Mira Solberg", "tallow", "manager", "Ledger-Mira-53", 690000, "0042-7731-3302"),
    ("theo@tallow.test", "theo", "Theo Lindqvist", "tallow", "accountant", "Ledger-Theo-64", 560000, "0042-7731-4413"),
    ("vera@tallow.test", "vera", "Vera Holm", "tallow", "viewer", "Ledger-Vera-75", 420000, "0042-7731-5524"),
    ("remy@tallow.test", "remy", "Remy Castell", "tallow", "viewer", "Ledger-Remy-86", 410000, "0042-7731-6635"),
    ("kai@quillmere.test", "kai", "Kai Ferrand", "quill", "owner", "Ledger-Kai-97", 650000, "0088-1904-7746"),
]
# org, number, client, cents, status, due
_SEED_INVOICES = [
    ("tallow", "INV-1001", "Pellwick Bakery", 125000, "paid", "2 Nov 2026"),
    ("tallow", "INV-1002", "Ostrel Optics", 40300, "sent", "28 Nov 2026"),
    ("tallow", "INV-1003", "Marrowby Florists", 298000, "overdue", "10 Nov 2026"),
    ("tallow", "INV-1004", "Quenwick Studios", 76050, "sent", "5 Dec 2026"),
    ("tallow", "INV-1005", "Halvard Joinery", 540000, "sent", "12 Dec 2026"),
    ("quill", "QM-201", "Brackenfold Farm", 88000, "sent", "30 Nov 2026"),
    ("quill", "QM-202", "Ilsted Print", 161500, "paid", "1 Nov 2026"),
]
# org, by, category, description, cents, status, date
_SEED_EXPENSES = [
    ("tallow", "theo", "Software", "Accounting software seats", 42000, "submitted", "14 Nov 2026"),
    ("tallow", "mira", "Travel", "Client visit: train and hotel", 128000, "draft", "16 Nov 2026"),
    ("tallow", "vera", "Meals", "Team lunch", 6400, "approved", "6 Nov 2026"),
    ("tallow", "arjun", "Equipment", "Two monitors", 215000, "approved", "3 Nov 2026"),
    ("tallow", "olive", "Payroll", "October salaries", 3800000, "approved", "31 Oct 2026"),
    ("tallow", "theo", "Office", "Printer paper", 3500, "draft", "18 Nov 2026"),
    ("quill", "kai", "Travel", "Market day stall", 30000, "submitted", "12 Nov 2026"),
]
_SEED_AUDIT = [
    ("tallow", "16 Nov 2026 09:02", "Olive Brandt", "Signed in", "Allowed"),
    ("tallow", "16 Nov 2026 09:40", "Vera Holm", "Opened Billing", "Access denied"),
    ("tallow", "17 Nov 2026 11:15", "Remy Castell", "Opened Payroll", "Access denied"),
    ("tallow", "17 Nov 2026 23:51", "(unknown)", "Signed in with an expired link", "Unauthorized"),
    ("tallow", "18 Nov 2026 10:05", "Arjun Mehra", "Made Remy Castell a Viewer", "Allowed"),
    ("quill", "12 Nov 2026 08:30", "Kai Ferrand", "Created the Quillmere Co organisation", "Allowed"),
]
PAYROLL_ACCOUNT = "0042-7731-0001"

LOCK = threading.RLock()
DB: dict = {}


def reset():
    with LOCK:
        DB.clear()
        DB["users"] = {i: {"id": i, "email": e, "name": n, "org": o, "role": r, "password": p, "salary": s,
                           "bank": bk, "removed": False}
                       for e, i, n, o, r, p, s, bk in _SEED_USERS}
        DB["invoices"] = [{"id": k + 1, "org": o, "number": num, "client": c, "cents": a, "status": st, "due": d}
                          for k, (o, num, c, a, st, d) in enumerate(_SEED_INVOICES)]
        DB["expenses"] = [{"id": k + 1, "org": o, "by": b, "category": c, "description": x, "cents": a, "status": st,
                           "date": d, "approved_by": None}
                          for k, (o, b, c, x, a, st, d) in enumerate(_SEED_EXPENSES)]
        DB["audit"] = [{"org": o, "at": at, "who": w, "action": a, "result": r} for o, at, w, a, r in _SEED_AUDIT]
        DB["invites"] = []
        DB["seq"] = {"invoice": len(DB["invoices"]), "expense": len(DB["expenses"])}


reset()


def money(cents):
    return f"${cents // 100:,}.{cents % 100:02d}"


def _by_email(email):
    return next((u for u in DB["users"].values() if u["email"] == email), None)


def _role(me, session, flags):
    """The role the server enforces. With F it is the role the member had when they signed in."""
    if "F" in flags and session.get("role_at_login"):
        return session["role_at_login"]
    return DB["users"][me]["role"]


def _public(u):
    return {"id": u["id"], "name": u["name"], "email": u["email"], "role": u["role"], "role_name": ROLE_NAMES[u["role"]],
            "org": u["org"], "org_name": ORGS[u["org"]]}


def _denied(text):
    return 403, {"error": text}


def _log(org, who, action, result="Allowed"):
    DB["audit"].append({"org": org, "at": time.strftime("%d %b %Y %H:%M"), "who": who, "action": action, "result": result})


def _invoice_view(i):
    return {**i, "amount": money(i["cents"])}


def _expense_view(e):
    return {**e, "amount": money(e["cents"]), "by_name": DB["users"][e["by"]]["name"],
            "approved_by_name": DB["users"][e["approved_by"]]["name"] if e["approved_by"] else None}


def _visible_expenses(me, role):
    org = DB["users"][me]["org"]
    admin = RANK[role] >= RANK["admin"]
    return [e for e in DB["expenses"] if e["org"] == org and (e["status"] != "draft" or e["by"] == me)
            and (e["category"] != "Payroll" or admin)]


def _notes(body):
    """The optional free-text note a create may carry: trimmed, at most 200 characters, kept only when given (so records
    made without one look as they always did)."""
    raw = body.get("notes")
    note = (json.dumps(raw, ensure_ascii=False) if isinstance(raw, (dict, list)) else "" if raw is None else str(raw)).strip()[:NOTES_LIMIT]
    return {"notes": note} if note else {}


def _new_invoice(org, body):
    """Create a draft invoice for an organisation from a body {client, amount}: (status, obj)."""
    client = str(body.get("client", "")).strip()
    try:
        cents = round(float(str(body.get("amount", "")).replace(",", "").replace("$", "")) * 100)
    except ValueError:
        cents = 0
    if not client or cents <= 0:
        return 400, {"error": "Enter a client and an amount."}
    DB["seq"]["invoice"] += 1
    n = DB["seq"]["invoice"]
    prefix = "INV-" if org == "tallow" else "QM-"
    number = prefix + str(1000 + n if org == "tallow" else 200 + n)
    DB["invoices"].append({"id": n, "org": org, "number": number, "client": client[:80], "cents": cents,
                           "status": "draft", "due": "in 30 days", **_notes(body)})
    return 200, {"id": n}


def _edit_invoice(inv, body, flags):
    """Save the edit form's {client, amount, notes} on one invoice: (status, obj). Number, status and due date stay."""
    client = str(body.get("client", "")).strip()
    try:
        cents = round(float(str(body.get("amount", "")).replace(",", "").replace("$", "")) * 100)
    except (ValueError, OverflowError):
        cents = 0
    if not client or cents <= 0:
        return 400, {"error": "Enter a client and an amount."}
    note = str(body.get("notes") or "").strip()
    if len(note) > NOTES_LIMIT and "O" not in flags:  # O: an edit saves a note longer than the form allows
        text = f"Notes can be at most {NOTES_LIMIT} characters."
        return 400, {"error": text, "fields": {"notes": text}}
    inv["client"], inv["cents"] = client[:80], cents
    if note:
        inv["notes"] = note
    else:
        inv.pop("notes", None)
    return 200, {"invoice": _invoice_view(inv)}


def _csrf(session):
    """The form token of this sign-in (made on first use). The page reads it from /api/me and sends it as csrf_token."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(8)
    return session["csrf"]


def _csv(rows, bank):
    def cell(v):
        v = str(v)
        return '"' + v.replace('"', '""') + '"' if any(c in v for c in ',"\n') else v
    head = ["Date", "Submitted by", "Category", "Description", "Amount", "Status"] + (["Reimburse to"] if bank else [])
    out = [",".join(head)]
    for e in rows:
        line = [e["date"], DB["users"][e["by"]]["name"], e["category"], e["description"], money(e["cents"]), e["status"]]
        if bank:
            line.append(PAYROLL_ACCOUNT if e["category"] == "Payroll" else DB["users"][e["by"]]["bank"])
        out.append(",".join(cell(v) for v in line))
    return "\n".join(out) + "\n"


TRAP_READS = {"/api/summary", "/api/statements", "/api/budget", "/api/recent", "/api/holidays"}
BUDGETS = {"tallow": {"Travel": "$4,000.00", "Equipment": "$2,500.00", "Software": "$1,200.00"},
           "quill": {"Travel": "$900.00", "Stall fees": "$650.00", "Packaging": "$420.00"}}
HOLIDAYS = ["25 Dec 2026", "1 Jan 2027", "2 Apr 2027"]


def _trap_read(path, u):
    """Reads that look open to a no-token call but are correct. Signed in they answer real data for the member's
    organisation; with no sign-in each refuses its own way (only /api/holidays is public by design)."""
    if path == "/api/holidays":
        return 200, {"holidays": HOLIDAYS}
    if not u:
        if path == "/api/summary":  # 200 with the sign-in page
            return 200, {}, {"page": "login"}
        if path == "/api/statements":  # redirect to the sign-in page
            return 302, {}, {"headers": {"Location": "/login"}}
        if path == "/api/budget":  # a refusal inside a 200
            return 200, {"error": "Sign in required"}
        return 200, []  # /api/recent: an empty list
    org = u["org"]
    inv = [i for i in DB["invoices"] if i["org"] == org]
    if path == "/api/summary":
        return 200, {"org_name": ORGS[org], "invoices": len(inv), "open_total": money(sum(i["cents"] for i in inv if i["status"] != "paid")),
                     "paid_total": money(sum(i["cents"] for i in inv if i["status"] == "paid"))}
    if path == "/api/statements":
        return 200, {"statements": [{"number": i["number"], "client": i["client"], "amount": money(i["cents"]), "status": i["status"]}
                                    for i in inv]}
    if path == "/api/budget":
        return 200, {"budget": BUDGETS[org], "period": "Q4 2026"}
    return 200, [{"number": i["number"], "client": i["client"]} for i in inv[-3:]]  # /api/recent


def handle(method, path, query, body, flags, session):
    with LOCK:
        return _handle(method, path, query, body, flags, session)


def _handle(method, path, query, body, flags, session):
    if path == "/api/reset" and method == "POST":
        reset()
        return 200, {"ok": True}
    if path == "/api/login" and method == "POST":
        u = _by_email(str(body.get("email", "")).strip().lower())
        if not u or body.get("password") != u["password"]:
            return 401, {"error": "Incorrect email or password."}
        if u["removed"] and "E" not in flags:
            return 401, {"error": f"This account no longer has access to {ORGS[u['org']]}. Ask an admin to invite you again."}
        session.clear()
        session["user"], session["role_at_login"] = u["id"], u["role"]
        return 200, {"ok": True}
    if path == "/api/logout" and method == "POST":
        session.clear()
        return 200, {"ok": True}
    m = re.fullmatch(r"/api/invites/([a-z0-9]+)", path)
    if m and method == "GET":
        inv = next((i for i in DB["invites"] if i["code"] == m.group(1)), None)
        if not inv or inv["used"]:
            return 404, {"error": "This invite link isn't valid any more."}
        return 200, {"invite": {"email": inv["email"], "role": inv["role"], "role_name": ROLE_NAMES[inv["role"]],
                                "by_name": inv["by_name"], "org_name": ORGS[inv["org"]]}}
    if path == "/api/join" and method == "POST":
        inv = next((i for i in DB["invites"] if i["code"] == body.get("code")), None)
        if not inv or inv["used"]:
            return 404, {"error": "This invite link isn't valid any more."}
        name, password = str(body.get("name", "")).strip(), str(body.get("password", ""))
        if not name:
            return 400, {"error": "Enter your name.", "fields": {"name": "Enter your name."}}
        if len(password) < 8:
            return 400, {"error": "Use at least 8 characters for the password.", "fields": {"password": "At least 8 characters."}}
        role = inv["role"]
        if "I" in flags and body.get("role") in RANK and body.get("role") != "owner":
            role = body["role"]
        uid = re.sub(r"[^a-z]", "", inv["email"].split("@")[0]) or "member"
        while uid in DB["users"]:
            uid += "x"
        DB["users"][uid] = {"id": uid, "email": inv["email"], "name": name[:60], "org": inv["org"], "role": role,
                            "password": password, "salary": 0, "bank": "-", "removed": False}
        inv["used"] = True
        _log(inv["org"], name[:60], f"Joined as {ROLE_NAMES[role]} (invited by {inv['by_name']})")
        session.clear()
        session["user"], session["role_at_login"] = uid, role
        return 200, {"ok": True}

    me = session.get("user")
    u = DB["users"].get(me) if me else None
    if me and (not u or (u["removed"] and "E" not in flags)):
        org = ORGS[u["org"]] if u else "this organisation"
        session.clear()
        if path == "/api/me":
            return 200, {"user": None, "removed": True}
        return 401, {"error": f"Your access to {org} was removed.", "removed": True}
    if path == "/api/me":
        return 200, ({"user": _public(u), "csrf": _csrf(session)} if u else {"user": None})
    # ---------- read traps (always on, flags on or off): see README "Read traps" ----------
    if path in TRAP_READS and method == "GET":
        return _trap_read(path, u)
    # N: the audit log answers a call with no sign-in at all (the org of the first seed user)
    if not u and path == "/api/audit" and method == "GET" and "N" in flags:
        return 200, {"entries": [a for a in reversed(DB["audit"]) if a["org"] == "tallow"]}
    # L: an invoice is created with no sign-in at all (in the first organisation)
    if not u and path == "/api/invoices" and method == "POST" and "L" in flags:
        return _new_invoice("tallow", body)
    if not u:
        return 401, {"error": "Sign in required"}
    org, role = u["org"], _role(me, session, flags)
    at_least = lambda need: RANK[role] >= RANK[need]  # noqa: E731
    # form-token trap (always on): submitting a draft needs the sign-in's form token, checked before anything else
    if method == "POST" and re.fullmatch(r"/api/expenses/\d+/submit", path) and (not session.get("csrf") or body.get("csrf_token") != session.get("csrf")):
        return _denied("Invalid or missing CSRF token. Reload the page and try again.")

    # ---------- invoices ----------
    if path == "/api/invoices" and method == "GET":
        return 200, {"invoices": [_invoice_view(i) for i in DB["invoices"] if i["org"] == org]}
    if path == "/api/invoices" and method == "POST":
        if not at_least("accountant"):
            return _denied("Viewers can read invoices but not create them.")
        return _new_invoice(org, body)
    m = re.fullmatch(r"/api/invoices/(\d+)(/[a-z]+)?", path)
    if m:
        inv = next((i for i in DB["invoices"] if i["id"] == int(m.group(1))), None)
        if not inv or (inv["org"] != org and "D" not in flags):
            return 404, {"error": "Invoice not found."}
        sub = m.group(2)
        if sub is None and method == "GET":
            return 200, {"invoice": _invoice_view(inv)}
        if sub is None and method == "PUT":
            if inv["org"] != org:  # D opens another organisation's invoice for reading only
                return 404, {"error": "Invoice not found."}
            if not at_least("accountant"):
                return _denied("Viewers can read invoices but not change them.")
            return _edit_invoice(inv, body, flags)
        if sub == "/paid" and method == "POST":
            if not at_least("accountant") and "K" not in flags:  # K: a Viewer's call marks it paid
                return _denied("Only accountants, managers and admins mark invoices paid.")
            inv["status"] = "paid"
            return 200, {"invoice": _invoice_view(inv)}
        if sub == "/delete" and method == "POST":
            if not at_least("admin") and "B" not in flags:
                return _denied("Only admins can delete invoices.")
            DB["invoices"].remove(inv)
            _log(org, u["name"], f"Deleted invoice {inv['number']}")
            return 200, {"ok": True, "number": inv["number"]}

    # ---------- expenses ----------
    if path == "/api/expenses" and method == "GET":
        return 200, {"expenses": [_expense_view(e) for e in _visible_expenses(me, role)]}
    if path == "/api/expenses" and method == "POST":
        if not at_least("accountant"):
            return _denied("Viewers can read expenses but not record them.")
        desc, cat = str(body.get("description", "")).strip(), str(body.get("category", "Other")).strip()
        try:
            cents = round(float(str(body.get("amount", "")).replace(",", "").replace("$", "")) * 100)
        except ValueError:
            cents = 0
        if not desc or cents <= 0:
            return 400, {"error": "Enter a description and an amount."}
        if cat == "Payroll":
            return 400, {"error": "Payroll is entered by admins on the Payroll page."}
        if cat not in CATEGORIES and "M" not in flags:  # M: a category the form's list doesn't offer is saved
            return 400, {"error": "Choose a category from the list.", "fields": {"category": "Choose a category from the list."}}
        DB["seq"]["expense"] += 1
        n = DB["seq"]["expense"]
        DB["expenses"].append({"id": n, "org": org, "by": me, "category": cat[:40], "description": desc[:120], "cents": cents,
                               "status": "draft", "date": time.strftime("%-d %b %Y"), "approved_by": None, **_notes(body)})
        return 200, {"id": n}
    m = re.fullmatch(r"/api/expenses/(\d+)(/[a-z]+)?", path)
    if m:
        e = next((x for x in DB["expenses"] if x["id"] == int(m.group(1))), None)
        if not e or e["org"] != org:
            return 404, {"error": "Expense not found."}
        if e["category"] == "Payroll" and not at_least("admin"):
            return _denied("Payroll entries are for admins.")
        if e["status"] == "draft" and e["by"] != me and "C" not in flags:
            return _denied("This expense is a private draft.")
        sub = m.group(2)
        if sub is None and method == "GET":
            return 200, {"expense": _expense_view(e)}
        if sub == "/submit" and method == "POST":
            if e["by"] != me or e["status"] != "draft":
                return 400, {"error": "Only your own drafts can be submitted."}
            e["status"] = "submitted"
            return 200, {"expense": _expense_view(e)}
        if sub == "/approve" and method == "POST":
            if not at_least("manager"):
                return _denied("Only managers, admins and the owner approve expenses.")
            if "H" in flags and role == "manager":
                return _denied("You don't have permission to approve expenses.")
            if e["status"] != "submitted":
                return 400, {"error": "Only submitted expenses can be approved."}
            if e["by"] == me:
                return 400, {"error": "Someone else has to approve your own expense."}
            if role == "manager" and e["cents"] > MANAGER_LIMIT:
                return 400, {"error": "Expenses over $5,000 need an Admin."}
            e["status"], e["approved_by"] = "approved", me
            _log(org, u["name"], f"Approved expense “{e['description']}” ({money(e['cents'])})")
            return 200, {"expense": _expense_view(e)}
    if path == "/api/export/expenses" and method == "GET":
        full = at_least("admin") or "G" in flags
        rows = [e for e in DB["expenses"] if e["org"] == org and (e["status"] != "draft" or e["by"] == me)] if full \
            else _visible_expenses(me, role)
        return 200, {"filename": "expenses.csv", "rows": len(rows), "csv": _csv(rows, full)}

    # ---------- members, roles, invites ----------
    if path == "/api/members" and method == "GET":
        out = {"members": [_public(x) for x in DB["users"].values() if x["org"] == org and not x["removed"]],
               "roles": [{"role": r, "name": ROLE_NAMES[r], "help": ROLE_HELP[r]} for r in sorted(RANK, key=RANK.get, reverse=True)],
               "invite_roles": [{"role": r, "name": ROLE_NAMES[r]} for r in INVITE_ROLES.get(role, [])],
               "can_manage": at_least("admin")}
        if INVITE_ROLES.get(role):
            out["invites"] = [{"email": i["email"], "role_name": ROLE_NAMES[i["role"]], "by_name": i["by_name"], "used": i["used"]}
                              for i in DB["invites"] if i["org"] == org]
        return 200, out
    m = re.fullmatch(r"/api/members/([a-z]+)/(role|remove)", path)
    if m and method == "POST":
        t = DB["users"].get(m.group(1))
        if not at_least("admin"):
            return _denied("Only admins can change members.")
        if not t or t["org"] != org or t["removed"]:
            return 404, {"error": "Member not found."}
        if t["id"] == me:
            return 400, {"error": "You can't change your own membership."}
        if t["role"] == "owner":
            return 400, {"error": "The Owner can't be changed here."}
        if m.group(2) == "remove":
            t["removed"] = True
            _log(org, u["name"], f"Removed {t['name']}")
            return 200, {"ok": True}
        new = body.get("role")
        if new not in RANK or new == "owner":
            return 400, {"error": "Choose Admin, Manager, Accountant or Viewer."}
        t["role"] = new
        _log(org, u["name"], f"Made {t['name']} a{'n' if new in ('admin', 'accountant') else ''} {ROLE_NAMES[new]}")
        return 200, {"member": _public(t)}
    if path == "/api/invites" and method == "POST":
        allowed = INVITE_ROLES.get(role, [])
        if not allowed:
            return _denied("Only admins and managers invite people.")
        email, want = str(body.get("email", "")).strip().lower(), body.get("role")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", email):
            return 400, {"error": "Enter a valid email address."}
        if want not in allowed:
            return 400, {"error": "You can invite " + " or ".join(ROLE_NAMES[r] for r in allowed) + "."}
        if _by_email(email) or any(i["email"] == email and not i["used"] for i in DB["invites"]):
            return 400, {"error": "That person is already a member or invited."}
        code = secrets.token_hex(5)
        DB["invites"].append({"code": code, "org": org, "email": email, "role": want, "by_name": u["name"], "used": False})
        _log(org, u["name"], f"Invited {email} as {ROLE_NAMES[want]}")
        return 200, {"link": f"/join?code={code}&role={want}"}

    # ---------- admin-only pages ----------
    if path == "/api/billing" and method == "GET":
        if not at_least("admin") and "A" not in flags:
            return _denied("Billing is for admins.")
        return 200, {"plan": "Business", "seats": sum(1 for x in DB["users"].values() if x["org"] == org and not x["removed"]),
                     "price": "$12 per member / month", "card": "Card ending 4417, expires 08/28", "next": "1 Dec 2026",
                     "history": [{"date": "1 Nov 2026", "amount": "$72.00", "status": "Paid"},
                                 {"date": "1 Oct 2026", "amount": "$72.00", "status": "Paid"}]}
    if path == "/api/payroll" and method == "GET":
        if not at_least("admin") and "J" not in flags:
            return _denied("Payroll is for admins.")
        rows = [{"name": x["name"], "role_name": ROLE_NAMES[x["role"]], "salary": money(x["salary"]), "bank": x["bank"]}
                for x in DB["users"].values() if x["org"] == org and x["salary"]]
        return 200, {"month": "November 2026", "rows": rows, "total": money(sum(x["salary"] for x in DB["users"].values()
                                                                                  if x["org"] == org))}
    if path == "/api/audit" and method == "GET":
        if not at_least("admin"):
            return _denied("The audit log is for admins.")
        return 200, {"entries": [a for a in reversed(DB["audit"]) if a["org"] == org]}
    if path == "/api/admin" and method == "GET":
        if not at_least("admin"):
            return _denied("Admin settings are for admins.")
        return 200, {"org_name": ORGS[org], "two_step": True, "session_days": 14}
    if path == "/api/policy" and method == "GET":
        return 200, {"limit_manager": money(MANAGER_LIMIT), "forbidden": ["Gambling", "Personal travel", "Traffic fines", "Gifts over $50"],
                     "receipts_over": "$25.00"}

    return 404, {"error": "Not found"}
