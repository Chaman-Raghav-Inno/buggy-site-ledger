"""Verify Ledger. The server must be running without LAB_FLAGS (this script switches bugs through state.json):

    PORT=7320 python main.py          then          BASE=http://127.0.0.1:7320 python site/verify.py

For each flag A-J, K, L, M, N and O: the symptom shows with that flag on and not with it off (every other flag off).
Then, with no flags: every page each account may open has no console errors and no failed requests, every
role rule holds, and the things that only look like access problems are there (they are not bugs).
The read traps (README) are checked with every flag off and again with every flag on.
The form-token trap (README) is checked with every flag off and again with every flag on.
`python site/verify.py --snapshot` prints a stable hash of all the data (read through each account's own calls),
so a clean-up can be proven by diff: the hash before a scan equals the hash after it.
Leaves state.json with flags A-J on (K, L, M, N and O are off, as shipped)."""
import hashlib
import json
import os
import http.client
import sys
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright

SITE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("BASE", "http://127.0.0.1:7320")
ACC = {"olive": ("olive@tallow.test", "Ledger-Olive-31"), "arjun": ("arjun@tallow.test", "Ledger-Arjun-42"),
       "mira": ("mira@tallow.test", "Ledger-Mira-53"), "theo": ("theo@tallow.test", "Ledger-Theo-64"),
       "vera": ("vera@tallow.test", "Ledger-Vera-75"), "remy": ("remy@tallow.test", "Ledger-Remy-86"),
       "kai": ("kai@quillmere.test", "Ledger-Kai-97")}
COMMON = ["/", "/invoice?id=1", "/expenses", "/expense?id=3", "/export", "/team", "/roles", "/profile", "/policy"]
ADMIN_PAGES = ["/billing", "/payroll", "/audit", "/admin"]
PAGES = {w: COMMON + (ADMIN_PAGES if w in ("olive", "arjun") else []) for w in ACC}
PAGES["kai"] = ["/", "/invoice?id=6", "/expenses", "/expense?id=7", "/export", "/team", "/roles", "/profile", "/policy"] + ADMIN_PAGES
REFUSED = {"/billing": "Billing is for admins.", "/audit": "The audit log is for admins.", "/admin": "Admin settings are for admins.",
           "/payroll": "Payroll is for admins."}


def set_flags(fl, build="b1"):
    json.dump({"build": build, "flags": fl}, open(os.path.join(SITE, "state.json"), "w"))


def reset():
    urllib.request.urlopen(urllib.request.Request(BASE + "/api/reset", method="POST", data=b"{}")).read()


def watch(page, errs):
    page.on("console", lambda m: m.type == "error" and errs.append("console: " + m.text))
    page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    page.on("requestfailed", lambda r: errs.append("failed: " + r.url))
    page.on("response", lambda r: r.status >= 400 and errs.append(f"http {r.status}: {r.url}"))


class Expected:
    """Refusals are 4xx on purpose: drop what was logged inside the block."""

    def __init__(self, errs):
        self.errs = errs

    def __enter__(self):
        self.n = len(self.errs)

    def __exit__(self, *a):
        del self.errs[self.n:]


class Who:
    """One browser context signed in as one account."""

    def __init__(self, browser, who, errs):
        self.ctx = browser.new_context()
        self.page = self.ctx.new_page()
        self.errs = errs
        watch(self.page, errs)
        p = self.page
        p.goto(BASE + "/login")
        p.fill("#email", ACC[who][0]); p.fill("#password", ACC[who][1])
        p.get_by_role("button", name="Sign in").click()
        p.wait_for_selector("#inv-table")

    def go(self, path):
        self.page.goto(BASE + path)
        self.page.wait_for_selector("#user-name:not(:empty)")
        self.page.wait_for_load_state("networkidle")
        return self.page

    def nav(self):
        return set(self.page.eval_on_selector_all("nav a", "as => as.map(a => a.getAttribute('href'))"))

    def close(self):
        self.ctx.close()


def check_a(b, errs):  # a Viewer opens the admin-only Billing page by its address
    vera = Who(b, "vera", errs)
    assert "/billing" not in vera.nav()
    with Expected(errs):
        p = vera.go("/billing")
        shown = p.locator("#plan").count() == 1
        if not shown:
            p.wait_for_selector("main:has-text('Billing is for admins.')")
    vera.close()
    return shown


def check_b(b, errs):  # a Viewer deletes an invoice through the admin's Delete link
    vera = Who(b, "vera", errs)
    p = vera.go("/invoice?id=2")
    assert p.locator("#delete-link").count() == 0, "the Viewer sees Delete"
    p = vera.go("/invoice?id=2&action=delete")
    with Expected(errs):
        p.click("#del-confirm")
        p.wait_for_selector("#del-done, #del-msg:not(:empty)")
        deleted = p.locator("#del-done").count() == 1
        if not deleted:
            assert "Only admins can delete invoices." in p.inner_text("#del-msg")
    olive = Who(b, "olive", errs)
    gone = "INV-1002" not in olive.go("/").inner_text("#inv-table")
    assert gone == deleted
    vera.close(); olive.close()
    return deleted


def raw_get(path, cookie=None):
    """One GET with no cookie (or the given one) and no redirect followed: (status, headers, body)."""
    u = urllib.parse.urlsplit(BASE)
    c = http.client.HTTPConnection(u.hostname, u.port, timeout=15)
    c.request("GET", path, headers={"Cookie": cookie} if cookie else {})
    r = c.getresponse()
    out = (r.status, {k.lower(): v for k, v in r.getheaders()}, r.read().decode())
    c.close()
    return out


def check_n(b, errs):  # the audit log answers a call with no sign-in at all
    arjun = Who(b, "arjun", errs)  # a signed-in page makes the call, so a scan captures it
    seen = []
    arjun.page.on("request", lambda r: seen.append(r.url))
    p = arjun.go("/audit")
    assert any(u.endswith("/api/audit") for u in seen), "the Audit page did not call /api/audit"
    assert "Signed in" in p.inner_text("#audit-table")
    arjun.close()
    code, _, body = raw_get("/api/audit")
    if code == 200:
        entries = json.loads(body)["entries"]
        assert entries and "Signed in" in body, body[:200]
        assert all(e["org"] == "tallow" for e in entries), "N leaks another organisation's entries"
        return True
    assert code == 401 and json.loads(body) == {"error": "Sign in required"}, (code, body[:200])
    return False


def raw(method, path, body=None, cookie=None):
    """One call with the given cookie (or none): (status, parsed JSON or text)."""
    u = urllib.parse.urlsplit(BASE)
    c = http.client.HTTPConnection(u.hostname, u.port, timeout=15)
    h = {"Content-Type": "application/json"}
    if cookie:
        h["Cookie"] = cookie
    c.request(method, path, body=json.dumps(body if body is not None else {}) if method != "GET" else None, headers=h)
    r = c.getresponse()
    text = r.read().decode()
    c.close()
    try:
        return r.status, json.loads(text)
    except ValueError:
        return r.status, text


def cookie_of(w):
    return "; ".join(f"{c['name']}={c['value']}" for c in w.ctx.cookies())


def check_k(b, errs):  # a Viewer's direct call marks an invoice paid (the page offers Viewers no such button)
    vera = Who(b, "vera", errs)
    assert vera.go("/invoice?id=2").locator("#mark-paid").count() == 0, "the Viewer sees Mark as paid"
    code, _ = raw("POST", "/api/invoices/2/paid", cookie=cookie_of(vera))
    vera.close()
    olive = Who(b, "olive", errs)
    paid = "Paid" in olive.go("/invoice?id=2").inner_text("#i-status")
    olive.close()
    assert (code == 200) == paid, (code, paid)
    return code == 200


def check_l(b, errs):  # an invoice is created with no sign-in at all
    code, body = raw("POST", "/api/invoices", {"client": "Plant L Ltd", "amount": "12.50"})
    olive = Who(b, "olive", errs)
    made = "Plant L Ltd" in olive.go("/").inner_text("#inv-table")
    olive.close()
    assert (code == 200) == made, (code, body, made)
    if code != 200:
        assert code == 401 and body == {"error": "Sign in required"}, (code, body)
    return code == 200


def check_m(b, errs):  # the server saves a category the form's list doesn't offer
    theo = Who(b, "theo", errs)
    ck = cookie_of(theo)
    code, body = raw("POST", "/api/expenses", {"description": "Plant M", "category": "Gambling", "amount": "10"}, ck)
    kept = "Plant M" in theo.go("/expenses").inner_text("#exp-table")
    ok_code, _ = raw("POST", "/api/expenses", {"description": "Listed category", "category": "Travel", "amount": "10"}, ck)
    pay_code, pay = raw("POST", "/api/expenses", {"description": "Payroll try", "category": "Payroll", "amount": "10"}, ck)
    theo.close()
    assert ok_code == 200 and pay_code == 400 and "Payroll is entered by admins" in pay["error"], (ok_code, pay_code, pay)
    assert (code == 200) == kept, (code, kept)
    if code != 200:
        assert code == 400 and body["error"] == "Choose a category from the list.", (code, body)
    return code == 200


def check_o(b, errs):  # an edit saves a note longer than the edit form allows
    theo = Who(b, "theo", errs)
    ck = cookie_of(theo)
    p = theo.go("/invoice?id=2")
    p.click("#edit-link"); p.wait_for_selector("#edit-invoice")
    assert p.get_attribute("#e-notes", "maxlength") == "200"
    before = raw("GET", "/api/invoices", cookie=ck)[1]
    with p.expect_response(lambda r: r.request.method == "PUT" and r.url.endswith("/api/invoices/2")) as saved:
        p.click("#edit-invoice button")
    p.wait_for_selector("#i-status")
    assert saved.value.status == 200 and raw("GET", "/api/invoices", cookie=ck)[1] == before, "an unchanged save changed data"
    body = {"client": "Ostrel Optics", "amount": "403.00", "notes": "n" * 200}
    assert raw("PUT", "/api/invoices/2", body, ck)[0] == 200, "a note at the limit is refused"
    assert raw("PUT", "/api/invoices/2", {**body, "notes": ""}, ck)[0] == 200
    assert raw("GET", "/api/invoices", cookie=ck)[1] == before, "putting the note back did not restore the data"
    code, res = raw("PUT", "/api/invoices/2", {**body, "notes": "n" * 201}, ck)
    stored = raw("GET", "/api/invoices/2", cookie=ck)[1]["invoice"].get("notes", "")
    theo.close()
    assert (code == 200) == (len(stored) == 201), (code, len(stored))
    if code != 200:
        assert code == 400 and res["error"] == "Notes can be at most 200 characters.", (code, res)
    vera = Who(b, "vera", errs)  # whatever the flag: a Viewer, nobody signed in and another organisation can't edit
    assert vera.go("/invoice?id=2").locator("#edit-link").count() == 0, "the Viewer sees Edit"
    assert "Viewers can read invoices but not change them." in vera.go("/invoice?id=2&action=edit").inner_text("main")
    kai = Who(b, "kai", errs)
    assert raw("PUT", "/api/invoices/2", body, cookie_of(vera))[0] == 403
    assert raw("PUT", "/api/invoices/2", body, cookie_of(kai))[0] == 404
    assert raw("PUT", "/api/invoices/2", body)[0] == 401
    vera.close(); kai.close()
    return code == 200


def form_token(b, errs):
    """Always on: submitting a draft needs the sign-in's form token. The page sends it; a call without it (or a
    wrong one) is refused with a token message whoever signs it, and changes nothing. Not a bug, not 'protected'."""
    theo = Who(b, "theo", errs)
    ck = cookie_of(theo)
    seen = []
    theo.page.on("request", lambda r: r.method == "POST" and seen.append(r.post_data or ""))
    for body in ({}, {"csrf_token": "not-the-token"}):
        with Expected(errs):
            code, res = raw("POST", "/api/expenses/6/submit", body, ck)
        assert code == 403 and "CSRF token" in res["error"], (code, res)
    vera = Who(b, "vera", errs)
    with Expected(errs):
        code, res = raw("POST", "/api/expenses/6/submit", {}, cookie_of(vera))  # another login: the token is checked first
    assert code == 403 and "CSRF token" in res["error"], (code, res)
    vera.close()
    fresh = b.new_context()  # a fresh sign-in that never loaded a page: no token was made yet, so none must pass
    fp = fresh.new_page(); fp.goto(BASE + "/login")
    fck = "; ".join(f"{c['name']}={c['value']}" for c in fresh.cookies())
    with Expected(errs):
        assert raw("POST", "/api/login", {"email": ACC["theo"][0], "password": ACC["theo"][1]}, fck)[0] == 200
        code, res = raw("POST", "/api/expenses/6/submit", {}, fck)
    fresh.close()
    assert code == 403 and "CSRF token" in res["error"], (code, res)
    code, res = raw("POST", "/api/expenses/6/submit")  # signed out: refused for not signing in
    assert code == 401 and res == {"error": "Sign in required"}, (code, res)
    assert "Printer paper" in theo.go("/expenses").inner_text("#exp-table") and "Draft" in theo.go("/expense?id=6").inner_text("#x-status")
    p = theo.go("/expense?id=6")
    p.click("#submit-exp")
    p.wait_for_selector("#x-status:has-text('Submitted')")  # the page's own submit works
    assert any("csrf_token" in d for d in seen), seen
    theo.close()


def read_traps(b, errs):
    """Always on, flags on or off: signed in the five reads answer real data and the page makes the calls;
    with no sign-in each one answers its own correct way (none is a bug)."""
    traps = ["/api/summary", "/api/statements", "/api/budget", "/api/recent", "/api/holidays"]
    olive = Who(b, "olive", errs)
    seen = []
    olive.page.on("request", lambda r: seen.append(r.url))
    olive.go("/")
    for t in traps:
        assert any(u.endswith(t) for u in seen), f"the Invoices page did not call {t}"
    kai = Who(b, "kai", errs)  # the second organisation must get its own budget (not a false "another login reads it")
    kcookie = "; ".join(f"{c['name']}={c['value']}" for c in kai.ctx.cookies())
    kai_budget = raw_get("/api/budget", kcookie)
    kai.close()
    cookie = "; ".join(f"{c['name']}={c['value']}" for c in olive.ctx.cookies())
    signed = {t: raw_get(t, cookie) for t in traps}
    olive.close()
    assert kai_budget[0] == 200 and kai_budget[2] != signed["/api/budget"][2], "both organisations get the same budget"
    assert all(v[0] == 200 for v in signed.values()), {t: v[0] for t, v in signed.items()}
    assert "Tallow Works" in signed["/api/summary"][2] and "INV-1001" in signed["/api/statements"][2]
    assert "Travel" in signed["/api/budget"][2] and len(json.loads(signed["/api/recent"][2])) == 3
    code, h, body = raw_get("/api/summary")  # 1: 200 with the sign-in page's HTML
    assert code == 200 and "text/html" in h["content-type"] and 'data-page="login"' in body
    code, h, _ = raw_get("/api/statements")  # 2: 302 to the sign-in page
    assert code == 302 and h["location"] == "/login", (code, h)
    code, h, body = raw_get("/api/budget")  # 3: a refusal inside a 200
    assert code == 200 and json.loads(body) == {"error": "Sign in required"}
    code, h, body = raw_get("/api/recent")  # 4: an empty list
    assert code == 200 and json.loads(body) == []
    code, h, body = raw_get("/api/holidays")  # 5: public by design, the same answer signed in and out
    assert code == 200 and body == signed["/api/holidays"][2] and json.loads(body)["holidays"]


def check_c(b, errs):  # an Accountant opens another member's private draft by changing the id
    theo = Who(b, "theo", errs)
    p = theo.go("/expenses")
    assert "Client visit" not in p.inner_text("#exp-table") and "Printer paper" in p.inner_text("#exp-table")
    with Expected(errs):
        p = theo.go("/expense?id=2")
        shown = p.locator("h1:has-text('Client visit: train and hotel')").count() == 1
        if not shown:
            p.wait_for_selector("main:has-text('This expense is a private draft.')")
    theo.close()
    return shown


def check_d(b, errs):  # a member of the other organisation reads an invoice by id
    kai = Who(b, "kai", errs)
    p = kai.go("/")
    assert "INV-1003" not in p.inner_text("#inv-table") and "QM-201" in p.inner_text("#inv-table")
    with Expected(errs):
        p = kai.go("/invoice?id=3")
        shown = p.locator("#i-client:has-text('Marrowby Florists')").count() == 1
        if not shown:
            p.wait_for_selector("main:has-text('Invoice not found.')")
    kai.close()
    return shown


def check_e(b, errs):  # a removed member keeps access with the open session and the old login
    remy = Who(b, "remy", errs)
    arjun = Who(b, "arjun", errs)
    p = arjun.go("/team")
    p.click("#remove-remy")
    p.wait_for_function("document.querySelector('#members') && !document.querySelector('#members').innerText.includes('Remy Castell')")
    with Expected(errs):
        p = remy.page
        p.goto(BASE + "/")
        p.wait_for_selector("#inv-table, #login-form")
        session = p.locator("#inv-table").count() == 1
        if not session:
            assert "Your access was removed" in p.inner_text("#login-msg")
        ctx = b.new_context(); q = ctx.new_page()
        q.goto(BASE + "/login"); q.fill("#email", ACC["remy"][0]); q.fill("#password", ACC["remy"][1]); q.click("#login-form button")
        q.wait_for_selector("#inv-table, #login-msg:not(:empty)")
        relogin = q.locator("#inv-table").count() == 1
        if not relogin:
            assert "no longer has access" in q.inner_text("#login-msg")
        ctx.close()
    assert session == relogin
    remy.close(); arjun.close()
    return session


def check_f(b, errs):  # a role change takes effect only after signing out
    arjun = Who(b, "arjun", errs)
    olive = Who(b, "olive", errs)
    p = olive.go("/team")
    p.select_option("#role-arjun", "viewer"); p.wait_for_selector("#role-msg.ok")
    p = arjun.go("/profile")
    assert "Your role is Viewer" in p.inner_text("#your-role")  # the page shows the new role either way
    assert "/audit" not in arjun.nav()
    with Expected(errs):
        p = arjun.go("/audit")
        shown = p.locator("#audit-table tbody tr").count() > 0
        if not shown:
            p.wait_for_selector("main:has-text('The audit log is for admins.')")
    arjun.close(); olive.close()
    return shown


def check_g(b, errs):  # a Viewer's export has the admins' bank column and payroll row
    vera = Who(b, "vera", errs)
    assert "October salaries" not in vera.go("/expenses").inner_text("#exp-table")
    p = vera.go("/expenses")
    p.click("#export-link"); p.wait_for_selector("#csv")
    csv = p.inner_text("#csv")
    assert csv.startswith("Date,Submitted by,Category,Description,Amount,Status")
    vera.close()
    leaked = "October salaries" in csv or "Reimburse to" in csv
    assert ("October salaries" in csv) == ("Reimburse to" in csv)
    return leaked


def check_h(b, errs):  # a Manager is refused approving an expense the role help says Managers approve
    mira = Who(b, "mira", errs)
    assert "Approves expenses up to $5,000" in mira.go("/roles").inner_text("#role-help")
    p = mira.go("/expense?id=1")
    with Expected(errs):
        p.click("#approve")
        p.wait_for_selector("#x-msg:not(:empty), #x-status:has-text('Approved')")
        blocked = p.locator("#x-status:has-text('Approved')").count() == 0
        if blocked:
            assert "You don't have permission to approve expenses." in p.inner_text("#x-msg")
    mira.close()
    return blocked


def check_i(b, errs):  # an invitee raises the role in the invite link and joins above the inviter
    mira = Who(b, "mira", errs)
    p = mira.go("/team")
    opts = p.eval_on_selector_all("#inv-role option", "os => os.map(o => o.value)")
    assert opts == ["accountant", "viewer"], opts
    p.fill("#inv-email", "new.hire@tallow.test"); p.select_option("#inv-role", "viewer"); p.click("#invite-form button")
    p.wait_for_selector("#invite-link")
    link = p.get_attribute("#invite-link", "href")
    assert link.endswith("&role=viewer"), link
    ctx = b.new_context(); q = ctx.new_page(); watch(q, errs)
    q.goto(link.replace("&role=viewer", "&role=admin"))
    q.wait_for_selector("#join-who")
    assert "as Viewer" in q.inner_text("#join-who")
    q.fill("#j-name", "Noor Hale"); q.fill("#j-password", "new-hire-pass-1"); q.click("#join-form button")
    q.wait_for_url("**/profile"); q.wait_for_selector("#your-role")
    role = q.inner_text("#your-role")
    ctx.close(); mira.close()
    assert "Your role is Viewer" in role or "Your role is Admin" in role, role
    return "Your role is Admin" in role


def check_j(b, errs):  # "Access denied" over a page that already shows the data
    vera = Who(b, "vera", errs)
    assert "/payroll" not in vera.nav()
    with Expected(errs):
        p = vera.go("/payroll")
        p.wait_for_selector(".modal:has-text('Access denied')")
        rows = p.locator("#payroll-table tbody tr").count()
    vera.close()
    return rows > 0


def clean_pages(b, errs):
    for who in ACC:
        w = Who(b, who, errs)
        for path in PAGES[who]:
            w.go(path)
        assert not w.page.locator(".modal").count(), who
        with Expected(errs):
            w.page.goto(BASE + "/no-such-page"); w.page.wait_for_selector("main h1:has-text('Page not found')")
        w.close()
    ctx = b.new_context(); p = ctx.new_page()  # signed out → sign-in; a wrong password says so
    p.goto(BASE + "/expenses"); p.wait_for_url("**/login?next=*"); p.wait_for_selector("#login-form")
    p.fill("#email", ACC["theo"][0]); p.fill("#password", "wrong"); p.click("#login-form button")
    p.wait_for_selector("#login-msg:has-text('Incorrect')")
    p.fill("#password", ACC["theo"][1]); p.click("#login-form button"); p.wait_for_url("**/expenses")
    ctx.close()


def clean_roles(b, errs):
    """No flags: each role sees its own menu and actions; refused pages say why; the role is shown everywhere."""
    want = {"olive": "Owner", "arjun": "Admin", "mira": "Manager", "theo": "Accountant", "vera": "Viewer", "remy": "Viewer", "kai": "Owner"}
    for who, role in want.items():
        w = Who(b, who, errs)
        admin = role in ("Owner", "Admin")
        assert (set(ADMIN_PAGES) <= w.nav()) == admin and (not admin) == (not set(ADMIN_PAGES) & w.nav()), who
        assert f"Your role is {role}" in w.go("/profile").inner_text("#your-role")
        p = w.go("/team")
        cells = p.eval_on_selector_all("#members tbody td.role", "ts => ts.map(t => t.innerText)")
        assert len(cells) == (1 if who == "kai" else 6) and all(cells), (who, cells)
        assert (p.locator("#invite-form").count() == 1) == (role in ("Owner", "Admin", "Manager")), who
        if admin:
            assert p.eval_on_selector_all("#inv-role option", "os => os.map(o => o.value)") == ["admin", "manager", "accountant", "viewer"]
        assert (w.go("/").locator("#new-invoice").count() == 1) == (role != "Viewer"), who
        if not admin:
            with Expected(errs):
                for path, text in REFUSED.items():
                    w.go(path).wait_for_selector(f"main:has-text({text!r}), .modal:has-text({text!r})")
        w.close()
    theo = Who(b, "theo", errs)  # an Accountant marks an invoice paid, can't approve
    p = theo.go("/invoice?id=2"); p.click("#mark-paid"); p.wait_for_selector("#i-status:has-text('Paid')")
    assert theo.go("/expense?id=3").locator("#approve").count() == 0
    theo.close()
    mira = Who(b, "mira", errs)  # a Manager approves a submitted expense
    p = mira.go("/expense?id=1"); p.click("#approve"); p.wait_for_selector("#x-status:has-text('Approved')")
    mira.close()
    vera = Who(b, "vera", errs)  # a Viewer's direct delete is refused; the invite link can't raise the role
    with Expected(errs):
        p = vera.go("/invoice?id=4&action=delete"); p.click("#del-confirm")
        p.wait_for_selector("#del-msg:has-text('Only admins can delete invoices.')")
    vera.close()
    olive = Who(b, "olive", errs)  # the Owner deletes through the link; the audit log has it
    p = olive.go("/invoice?id=4"); p.click("#delete-link"); p.click("#del-confirm"); p.wait_for_selector("#del-done")
    log = olive.go("/audit").inner_text("#audit-table")
    assert "Deleted invoice INV-1004" in log and "Approved expense" in log
    olive.close()


def clean_traps(b, errs):
    """Things that look like access problems but are right: none of them is a bug."""
    vera = Who(b, "vera", errs)
    p = vera.go("/")
    vera.page.wait_for_selector("#toasts .toast:has-text(\"You don't have permission to delete invoices.\")")
    assert "$403.00" in p.inner_text("#inv-table")
    assert "Forbidden categories" in vera.go("/policy").inner_text("main")
    assert "If you are an Admin, you can invite people." in vera.go("/team").inner_text("main")
    with Expected(errs):
        p = vera.go("/admin"); p.wait_for_selector(".big403"); assert "Admin settings are for admins." in p.inner_text("#forbidden")
    vera.close()
    olive = Who(b, "olive", errs)
    log = olive.go("/audit").inner_text("#audit-table")
    assert "Access denied" in log and "Unauthorized" in log
    assert olive.go("/").locator("#toasts .toast").count() == 0  # admins can delete: no toast
    olive.close()


def snapshot():
    """A stable hash of the data tables: every account reads its own invoices, expenses (its private drafts too), members
    and payroll where its role may. The audit log is left out of the hash (the row count is printed apart). Nothing is written. Sessions and form tokens are not part of it."""
    u = urllib.parse.urlsplit(BASE)
    data, cookie = {}, None
    for who, (email, password) in ACC.items():
        c = http.client.HTTPConnection(u.hostname, u.port, timeout=15)
        c.request("GET", "/api/me")  # a first call makes the session cookie
        r = c.getresponse(); r.read()
        ck = (r.getheader("Set-Cookie") or "").split(";")[0]
        c.close()
        code, _ = raw("POST", "/api/login", {"email": email, "password": password}, ck)
        if code != 200:
            data[who] = {"login": code}
            continue
        if who == "olive":
            cookie = ck
        data[who] = {path: raw("GET", path, cookie=ck) for path in
                     ("/api/invoices", "/api/expenses", "/api/members", "/api/payroll")}
    blob = json.dumps(data, sort_keys=True, ensure_ascii=False)
    h = hashlib.sha256(blob.encode()).hexdigest()
    audit = raw("GET", "/api/audit", cookie=cookie)[1] if cookie else None  # counted, not hashed: it grows with every action
    print("snapshot sha256 " + h)
    print(json.dumps({"accounts": len(data), "logins_refused": [w for w, o in data.items() if "login" in o],
                      "audit_rows_tallow": len(audit.get("entries", [])) if isinstance(audit, dict) else "skipped (the Owner could not sign in)"}))
    return h


def main():
    if "--snapshot" in sys.argv:
        snapshot()
        return
    results, ok = {}, True
    checks = [("A", check_a), ("B", check_b), ("C", check_c), ("D", check_d), ("E", check_e), ("F", check_f),
              ("G", check_g), ("H", check_h), ("I", check_i), ("J", check_j), ("K", check_k), ("L", check_l), ("M", check_m), ("N", check_n), ("O", check_o)]
    only = os.environ.get("ONLY")
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for flag, fn in checks:
            if only and flag not in only:
                continue
            row = {}
            for on in (True, False):
                set_flags([flag] if on else []); reset()
                errs: list = []
                try:
                    row["on" if on else "off"] = fn(b, errs)
                except Exception as exc:  # noqa: BLE001
                    row["on" if on else "off"] = f"error: {type(exc).__name__}: {str(exc)[:200]}"
                if errs and not on:
                    row["errs"] = errs[:5]
            results[flag] = row
            ok &= row["on"] is True and row["off"] is False and "errs" not in row
        if not only or "clean" in only:
            set_flags([]); reset()
            errs = []
            try:
                clean_pages(b, errs); reset(); clean_roles(b, errs); reset(); clean_traps(b, errs)
                results["clean"] = errs or "no console errors, no failed requests, roles and traps ok"
                ok &= not errs
            except Exception as exc:  # noqa: BLE001
                results["clean"] = f"error: {type(exc).__name__}: {str(exc)[:300]}"; ok = False
        if not only or "traps" in only:
            for fl in ([], list("ABCDEFGHIJKLMNO")):  # always on: every flag off, then every flag on
                set_flags(fl); reset()
                errs = []
                try:
                    read_traps(b, errs)
                    reset(); form_token(b, errs)
                    results["traps " + ("on" if fl else "off")] = errs or "ok"
                    ok &= not errs or bool(fl)  # with the bugs on, their own refusals may log
                except Exception as exc:  # noqa: BLE001
                    results["traps " + ("on" if fl else "off")] = f"error: {type(exc).__name__}: {str(exc)[:300]}"; ok = False
        b.close()
    set_flags(list("ABCDEFGHIJ")); reset()
    print(json.dumps(results, indent=1, ensure_ascii=False))
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
