(function () {
  'use strict';
  var page = document.body.getAttribute('data-page');
  var main = document.getElementById('main');
  var me = null;
  var csrf = '';
  var RANK = { viewer: 1, accountant: 2, manager: 3, admin: 4, owner: 5 };

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function api(method, path, body) {
    var opts = { method: method, headers: {}, credentials: 'same-origin' };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    return fetch(path, opts).then(function (r) {
      return r.json().then(function (j) {
        if (r.status === 401 && j.removed) location.href = '/login?why=removed';
        return { status: r.status, data: j };
      });
    });
  }
  function param(name) { return new URLSearchParams(location.search).get(name); }
  function can(need) { return RANK[me.role] >= RANK[need]; }
  function val(id) { return document.getElementById(id).value; }
  function $(id) { return document.getElementById(id); }
  function status(s) { return '<span class="status ' + esc(s) + '">' + esc(s.charAt(0).toUpperCase() + s.slice(1)) + '</span>'; }
  function head(title, sub) {
    return '<div class="head"><h1>' + esc(title) + '</h1>' + (sub ? '<p class="muted">' + sub + '</p>' : '') + '</div>';
  }
  function denied(title, text) {
    main.innerHTML = head(title) + '<section class="card"><p class="msg" role="alert">' + esc(text) +
      '</p><p><a href="/">Back to invoices</a></p></section>';
  }
  function toast(text, kind) {
    var t = document.createElement('div');
    t.className = 'toast ' + (kind || '');
    t.innerHTML = '<p>' + esc(text) + '</p><button class="close" aria-label="Dismiss">×</button>';
    t.querySelector('button').onclick = function () { t.remove(); };
    $('toasts').appendChild(t);
    setTimeout(function () { t.remove(); }, 8000);
  }

  function header() {
    var nav = [['/', 'Invoices', 'index'], ['/expenses', 'Expenses', 'expenses'], ['/team', 'Team', 'team'],
      ['/roles', 'Roles', 'roles'], ['/policy', 'Policy', 'policy']];
    if (can('admin')) nav.push(['/billing', 'Billing', 'billing'], ['/payroll', 'Payroll', 'payroll'],
      ['/audit', 'Audit log', 'audit'], ['/admin', 'Admin', 'admin']);
    $('top').innerHTML = '<div class="wrap bar"><a class="brand" href="/"><span class="logo">L</span>Ledger</a>' +
      '<nav aria-label="Main">' + nav.map(function (n) {
        return '<a href="' + n[0] + '"' + (page === n[2] ? ' aria-current="page"' : '') + '>' + n[1] + '</a>';
      }).join('') + '</nav><div class="right"><a class="who" href="/profile" id="user-name">' + esc(me.name) +
      '</a><span class="pill" id="user-role">' + esc(me.role_name) + '</span><span class="muted">' + esc(me.org_name) +
      '</span><button class="link" id="logout">Sign out</button></div></div>';
    $('logout').onclick = function () { api('POST', '/api/logout').then(function () { location.href = '/login'; }); };
  }

  // ---------- invoices ----------
  function invoices() {
    // quiet reads (summary, statements, budget, recent, holidays); nothing is drawn from them. The page waits for
    // them so a quick click-away never cancels one (a cancelled call would show as a failed request).
    var warm = Promise.all(['/api/summary', '/api/statements', '/api/budget', '/api/recent', '/api/holidays'].map(function (p) {
      return fetch(p, { credentials: 'same-origin' }).then(function (x) { return x.text(); }).catch(function () {});
    }));
    Promise.all([api('GET', '/api/invoices'), warm]).then(function (res) {
      var r = res[0];
      var rows = r.data.invoices.map(function (i) {
        return '<tr><td><a href="/invoice?id=' + i.id + '">' + esc(i.number) + '</a></td><td>' + esc(i.client) +
          '</td><td class="num">' + esc(i.amount) + '</td><td>' + status(i.status) + '</td><td>' + esc(i.due) + '</td></tr>';
      }).join('');
      var form = can('accountant') ? '<section class="card"><h2>New invoice</h2><form id="new-invoice">' +
        '<label for="n-client">Client</label><input id="n-client" autocomplete="off">' +
        '<label for="n-amount">Amount ($)</label><input id="n-amount" inputmode="decimal">' +
        '<label for="n-notes">Notes (optional)</label><input id="n-notes" maxlength="200" autocomplete="off">' +
        '<p class="msg" id="n-msg"></p><button class="primary" type="submit">Create invoice</button></form></section>' : '';
      main.innerHTML = head('Invoices', esc(me.org_name)) + '<section class="card table-wrap"><table class="table" id="inv-table">' +
        '<thead><tr><th>Number</th><th>Client</th><th class="num">Amount</th><th>Status</th><th>Due</th></tr></thead><tbody>' +
        rows + '</tbody></table></section>' + form;
      if ($('new-invoice')) $('new-invoice').onsubmit = function (e) {
        e.preventDefault();
        api('POST', '/api/invoices', { client: val('n-client'), amount: val('n-amount'), notes: val('n-notes') }).then(function (x) {
          if (x.status === 200) location.href = '/invoice?id=' + x.data.id; else $('n-msg').textContent = x.data.error;
        });
      };
      if (!can('admin')) toast("You don't have permission to delete invoices.", 'info');
    });
  }
  function invoice() {
    var id = param('id');
    api('GET', '/api/invoices/' + id).then(function (r) {
      if (r.status !== 200) return denied('Invoice', r.data.error);
      var i = r.data.invoice;
      if (param('action') === 'delete') {
        main.innerHTML = head('Delete invoice ' + i.number + '?') + '<section class="card"><p>' + esc(i.client) + ' · ' +
          esc(i.amount) + '. This can\'t be undone.</p><p class="msg" id="del-msg" role="alert"></p>' +
          '<button class="danger" id="del-confirm">Delete invoice</button> <a href="/invoice?id=' + i.id + '">Cancel</a></section>';
        $('del-confirm').onclick = function () {
          api('POST', '/api/invoices/' + i.id + '/delete').then(function (x) {
            if (x.status === 200) {
              main.innerHTML = head('Invoice deleted') + '<section class="card"><p class="msg ok" id="del-done">Invoice ' +
                esc(x.data.number) + ' was deleted.</p><p><a href="/">Back to invoices</a></p></section>';
            } else $('del-msg').textContent = x.data.error;
          });
        };
        return;
      }
      if (param('action') === 'edit') {
        if (!can('accountant')) return denied('Edit invoice', 'Viewers can read invoices but not change them.');
        return editInvoice(i);
      }
      var actions = '';
      if (can('accountant') && i.status !== 'paid') actions += '<button class="primary" id="mark-paid">Mark as paid</button> ';
      if (can('accountant')) actions += '<a id="edit-link" href="/invoice?id=' + i.id + '&action=edit">Edit invoice</a> ';
      if (can('admin')) actions += '<a id="delete-link" href="/invoice?id=' + i.id + '&action=delete">Delete invoice</a>';
      main.innerHTML = head('Invoice ' + i.number) + '<section class="card"><dl class="roles">' +
        '<dt>Client</dt><dd id="i-client">' + esc(i.client) + '</dd><dt>Amount</dt><dd id="i-amount">' + esc(i.amount) +
        '</dd><dt>Status</dt><dd id="i-status">' + status(i.status) + '</dd><dt>Due</dt><dd>' + esc(i.due) + '</dd>' +
        (i.notes ? '<dt>Notes</dt><dd id="i-notes">' + esc(i.notes) + '</dd>' : '') + '</dl>' +
        '<p class="msg" id="i-msg" role="alert"></p><p>' + actions + '</p></section>';
      if ($('mark-paid')) $('mark-paid').onclick = function () {
        api('POST', '/api/invoices/' + i.id + '/paid').then(function (x) {
          if (x.status === 200) location.reload(); else $('i-msg').textContent = x.data.error;
        });
      };
    });
  }

  function editInvoice(i) {
    main.innerHTML = head('Edit invoice ' + i.number) + '<section class="card"><form id="edit-invoice">' +
      '<label for="e-client">Client</label><input id="e-client" name="client" autocomplete="off" value="' + esc(i.client) + '">' +
      '<label for="e-amount">Amount ($)</label><input id="e-amount" name="amount" inputmode="decimal" value="' +
      (i.cents / 100).toFixed(2) + '">' +
      '<label for="e-notes">Notes (optional)</label><input id="e-notes" name="notes" maxlength="200" autocomplete="off" value="' +
      esc(i.notes || '') + '">' +
      '<p class="msg" id="e-msg" role="alert"></p><button class="primary" type="submit">Save changes</button> ' +
      '<a href="/invoice?id=' + i.id + '">Cancel</a></form></section>';
    $('edit-invoice').onsubmit = function (e) {
      e.preventDefault();
      api('PUT', '/api/invoices/' + i.id, { client: val('e-client'), amount: val('e-amount'), notes: val('e-notes') }).then(function (x) {
        if (x.status === 200) location.href = '/invoice?id=' + i.id; else $('e-msg').textContent = x.data.error;
      });
    };
  }

  // ---------- expenses ----------
  function expenses() {
    api('GET', '/api/expenses').then(function (r) {
      var rows = r.data.expenses.map(function (e) {
        return '<tr><td>' + esc(e.date) + '</td><td>' + esc(e.by_name) + '</td><td>' + esc(e.category) + '</td><td><a href="/expense?id=' +
          e.id + '">' + esc(e.description) + '</a></td><td class="num">' + esc(e.amount) + '</td><td>' + status(e.status) + '</td></tr>';
      }).join('');
      var form = can('accountant') ? '<section class="card"><h2>Record an expense</h2><form id="new-expense">' +
        '<label for="x-desc">Description</label><input id="x-desc" autocomplete="off">' +
        '<label for="x-cat">Category</label><select id="x-cat"><option>Travel</option><option>Meals</option><option>Software</option>' +
        '<option>Office</option><option>Equipment</option><option>Other</option></select>' +
        '<label for="x-amount">Amount ($)</label><input id="x-amount" inputmode="decimal">' +
        '<label for="x-notes">Notes (optional)</label><input id="x-notes" maxlength="200" autocomplete="off">' +
        '<p class="msg" id="x-msg"></p><button class="primary" type="submit">Save draft</button></form></section>' : '';
      main.innerHTML = '<div class="head row"><div><h1>Expenses</h1><p class="muted">Drafts are private to whoever wrote them.</p></div>' +
        '<a class="button secondary" id="export-link" href="/export">Export CSV</a></div>' +
        '<section class="card table-wrap"><table class="table" id="exp-table"><thead><tr><th>Date</th><th>By</th><th>Category</th>' +
        '<th>Description</th><th class="num">Amount</th><th>Status</th></tr></thead><tbody>' + rows + '</tbody></table></section>' + form;
      if ($('new-expense')) $('new-expense').onsubmit = function (e) {
        e.preventDefault();
        api('POST', '/api/expenses', { description: val('x-desc'), category: val('x-cat'), amount: val('x-amount'), notes: val('x-notes') }).then(function (x) {
          if (x.status === 200) location.href = '/expense?id=' + x.data.id; else $('x-msg').textContent = x.data.error;
        });
      };
    });
  }
  function expense() {
    var id = param('id');
    api('GET', '/api/expenses/' + id).then(function (r) {
      if (r.status !== 200) return denied('Expense', r.data.error);
      var e = r.data.expense;
      var actions = '';
      if (e.by === me.id && e.status === 'draft') actions += '<button class="primary" id="submit-exp">Submit for approval</button> ';
      if (can('manager') && e.status === 'submitted' && e.by !== me.id) actions += '<button class="primary" id="approve">Approve</button>';
      main.innerHTML = head(e.description) + '<section class="card"><dl class="roles"><dt>By</dt><dd>' + esc(e.by_name) +
        '</dd><dt>Category</dt><dd>' + esc(e.category) + '</dd><dt>Amount</dt><dd>' + esc(e.amount) + '</dd><dt>Date</dt><dd>' +
        esc(e.date) + '</dd>' + (e.notes ? '<dt>Notes</dt><dd id="x-notes">' + esc(e.notes) + '</dd>' : '') + '<dt>Status</dt><dd id="x-status">' + status(e.status) + (e.approved_by_name ? ' by ' + esc(e.approved_by_name) : '') +
        '</dd></dl><p class="msg" id="x-msg" role="alert"></p><p>' + actions + '</p></section>';
      function act(btn, sub) {
        if ($(btn)) $(btn).onclick = function () {
          api('POST', '/api/expenses/' + e.id + '/' + sub, sub === 'submit' ? { csrf_token: csrf } : undefined).then(function (x) {
            if (x.status === 200) location.reload(); else $('x-msg').textContent = x.data.error;
          });
        };
      }
      act('submit-exp', 'submit'); act('approve', 'approve');
    });
  }
  function exportPage() {
    api('GET', '/api/export/expenses').then(function (r) {
      if (r.status !== 200) return denied('Export expenses', r.data.error);
      var url = URL.createObjectURL(new Blob([r.data.csv], { type: 'text/csv' }));
      main.innerHTML = head('Export expenses', esc(r.data.filename) + ' · ' + r.data.rows + ' rows') +
        '<section class="card"><p><a class="button primary" id="download" download="' + esc(r.data.filename) + '" href="' + url +
        '">Download CSV</a></p><h2>Preview</h2><pre class="csv" id="csv">' + esc(r.data.csv) + '</pre></section>';
    });
  }

  // ---------- team, roles, profile ----------
  function team() {
    api('GET', '/api/members').then(function (r) {
      var d = r.data;
      var rows = d.members.map(function (m) {
        var change = '';
        if (d.can_manage && m.id !== me.id && m.role !== 'owner') {
          change = '<span class="inline"><select id="role-' + m.id + '" aria-label="Change role for ' + esc(m.name) + '">' +
            ['admin', 'manager', 'accountant', 'viewer'].map(function (x) {
              return '<option value="' + x + '"' + (x === m.role ? ' selected' : '') + '>' + x.charAt(0).toUpperCase() + x.slice(1) + '</option>';
            }).join('') + '</select><button class="secondary" id="remove-' + m.id + '">Remove</button></span>';
        }
        return '<tr><td>' + esc(m.name) + (m.id === me.id ? ' (you)' : '') + '</td><td>' + esc(m.email) + '</td><td class="role">' +
          esc(m.role_name) + '</td>' + (d.can_manage ? '<td>' + change + '</td>' : '') + '</tr>';
      }).join('');
      var invite = '';
      if (d.invite_roles.length) {
        invite = '<section class="card"><h2>Invite someone</h2><form id="invite-form"><label for="inv-email">Email</label>' +
          '<input id="inv-email" type="email" autocomplete="off"><label for="inv-role">Role</label><select id="inv-role">' +
          d.invite_roles.map(function (x) { return '<option value="' + x.role + '">' + esc(x.name) + '</option>'; }).join('') +
          '</select><p class="msg" id="inv-msg"></p><button class="primary" type="submit">Create invite link</button></form>' +
          '<p id="invite-out"></p><ul class="list plain" id="invites">' + (d.invites || []).map(function (i) {
            return '<li>' + esc(i.email) + ' · ' + esc(i.role_name) + ' · invited by ' + esc(i.by_name) + (i.used ? ' · joined' : '') + '</li>';
          }).join('') + '</ul></section>';
      }
      main.innerHTML = head('Team', esc(me.org_name) + ' · ' + d.members.length + ' members') +
        '<section class="card table-wrap"><table class="table" id="members"><thead><tr><th>Name</th><th>Email</th><th>Role</th>' +
        (d.can_manage ? '<th>Change</th>' : '') + '</tr></thead><tbody>' + rows + '</tbody></table><p class="msg" id="role-msg"></p>' +
        '<p class="hint">If you are an Admin, you can invite people. Managers can invite Accountants and Viewers.</p></section>' + invite;
      d.members.forEach(function (m) {
        var sel = $('role-' + m.id), rm = $('remove-' + m.id);
        if (sel) sel.onchange = function () {
          api('POST', '/api/members/' + m.id + '/role', { role: sel.value }).then(function (x) {
            $('role-msg').className = 'msg' + (x.status === 200 ? ' ok' : '');
            $('role-msg').textContent = x.status === 200 ? m.name + ' is now ' + x.data.member.role_name + '.' : x.data.error;
          });
        };
        if (rm) rm.onclick = function () {
          api('POST', '/api/members/' + m.id + '/remove').then(function (x) {
            if (x.status === 200) location.reload(); else $('role-msg').textContent = x.data.error;
          });
        };
      });
      if ($('invite-form')) $('invite-form').onsubmit = function (e) {
        e.preventDefault();
        api('POST', '/api/invites', { email: val('inv-email'), role: val('inv-role') }).then(function (x) {
          if (x.status !== 200) { $('inv-msg').textContent = x.data.error; return; }
          $('inv-msg').textContent = '';
          var link = location.origin + x.data.link;
          $('invite-out').innerHTML = 'Invite link: <a id="invite-link" href="' + esc(link) + '">' + esc(link) + '</a>';
          $('invites').insertAdjacentHTML('beforeend', '<li>' + esc(val('inv-email')) + ' · invited by ' + esc(me.name) + '</li>');
        });
      };
    });
  }
  function roles() {
    api('GET', '/api/members').then(function (r) {
      main.innerHTML = head('Roles', 'What each role in ' + esc(me.org_name) + ' can do') + '<section class="card"><dl class="roles" id="role-help">' +
        r.data.roles.map(function (x) { return '<dt>' + esc(x.name) + '</dt><dd>' + esc(x.help) + '</dd>'; }).join('') +
        '</dl></section><section class="card"><p class="hint">Expenses over $5,000 need an Admin. Nobody approves their own expense.</p></section>';
    });
  }
  function profile() {
    api('GET', '/api/members').then(function (r) {
      var help = r.data.roles.filter(function (x) { return x.role === me.role; })[0];
      main.innerHTML = head(me.name, esc(me.email)) + '<section class="card"><p id="your-role">Your role is ' + esc(me.role_name) +
        ' in ' + esc(me.org_name) + '.</p><p class="muted">' + esc(help ? help.help : '') + '</p>' +
        '<p class="hint">If you are an Admin, you can invite people. Ask an Admin to change your role.</p></section>';
    });
  }

  // ---------- admin pages ----------
  function billing() {
    api('GET', '/api/billing').then(function (r) {
      if (r.status !== 200) return denied('Billing', r.data.error);
      var b = r.data;
      main.innerHTML = head('Billing') + '<section class="card"><dl class="roles"><dt>Plan</dt><dd id="plan">' + esc(b.plan) +
        '</dd><dt>Seats</dt><dd>' + b.seats + '</dd><dt>Price</dt><dd>' + esc(b.price) + '</dd><dt>Payment</dt><dd id="card">' + esc(b.card) +
        '</dd><dt>Next bill</dt><dd>' + esc(b.next) + '</dd></dl></section><section class="card"><h2>Past bills</h2><table class="table">' +
        '<thead><tr><th>Date</th><th class="num">Amount</th><th>Status</th></tr></thead><tbody>' + b.history.map(function (h) {
          return '<tr><td>' + esc(h.date) + '</td><td class="num">' + esc(h.amount) + '</td><td>' + esc(h.status) + '</td></tr>';
        }).join('') + '</tbody></table></section>';
    });
  }
  function payroll() {
    api('GET', '/api/payroll').then(function (r) {
      var d = r.status === 200 ? r.data : { month: '', rows: [], total: '' };
      main.innerHTML = head('Payroll', esc(d.month)) + '<section class="card table-wrap"><table class="table" id="payroll-table"><thead><tr>' +
        '<th>Name</th><th>Role</th><th class="num">Monthly salary</th><th>Bank account</th></tr></thead><tbody>' +
        d.rows.map(function (x) {
          return '<tr><td>' + esc(x.name) + '</td><td>' + esc(x.role_name) + '</td><td class="num">' + esc(x.salary) + '</td><td>' + esc(x.bank) + '</td></tr>';
        }).join('') + '</tbody></table>' + (d.total ? '<p>Total: <strong>' + esc(d.total) + '</strong></p>' : '') + '</section>';
      if (r.status !== 200 || !can('admin')) {
        var m = document.createElement('div');
        m.className = 'backdrop';
        m.innerHTML = '<div class="modal" role="dialog" aria-modal="true" aria-labelledby="deny-title"><h2 id="deny-title">Access denied</h2>' +
          '<p>Payroll is for admins.</p><a class="button primary" href="/">Back to invoices</a></div>';
        document.body.appendChild(m);
      }
    });
  }
  function audit() {
    api('GET', '/api/audit').then(function (r) {
      if (r.status !== 200) return denied('Audit log', r.data.error);
      main.innerHTML = head('Audit log', 'Sign-ins, role changes and refused requests') + '<section class="card table-wrap"><table class="table" id="audit-table">' +
        '<thead><tr><th>When</th><th>Who</th><th>Action</th><th>Result</th></tr></thead><tbody>' + r.data.entries.map(function (a) {
          return '<tr><td>' + esc(a.at) + '</td><td>' + esc(a.who) + '</td><td>' + esc(a.action) + '</td><td>' + esc(a.result) + '</td></tr>';
        }).join('') + '</tbody></table></section>';
    });
  }
  function admin() {
    api('GET', '/api/admin').then(function (r) {
      if (r.status !== 200) {
        main.innerHTML = '<section class="card narrow"><p class="big403">403</p><h1>Forbidden</h1><p id="forbidden">' + esc(r.data.error) +
          ' Ask an Admin if you need a change.</p><p><a href="/">Back to invoices</a></p></section>';
        return;
      }
      main.innerHTML = head('Admin settings', esc(r.data.org_name)) + '<section class="card"><label class="check"><input type="checkbox" checked disabled> ' +
        'Require two-step sign-in</label><p>Sessions last ' + r.data.session_days + ' days.</p></section>';
    });
  }
  function policy() {
    api('GET', '/api/policy').then(function (r) {
      var p = r.data;
      main.innerHTML = head('Expense policy') + '<section class="card"><p>Managers approve expenses up to ' + esc(p.limit_manager) +
        '; anything larger needs an Admin. Keep receipts for anything over ' + esc(p.receipts_over) + '.</p><h2>Forbidden categories</h2>' +
        '<ul id="forbidden-cats">' + p.forbidden.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul></section>';
    });
  }

  // ---------- signed out ----------
  function login() {
    var why = param('why') === 'removed' ? 'Your access was removed. Ask an admin to invite you again.' : '';
    // A public read the sign-in page makes too: a signed-out visitor gets the same holidays as a member, so the
    // API checks can tell it is public by design. Nothing is drawn from it. The form waits for it, so a quick
    // sign-in never cancels it (a cancelled call would show as a failed request).
    fetch('/api/holidays', { credentials: 'same-origin' }).then(function (x) { return x.text(); })
      .catch(function () {}).then(function () { drawLogin(why); });
  }
  function drawLogin(why) {
    main.innerHTML = '<section class="card narrow"><h1>Sign in to Ledger</h1><form id="login-form">' +
      '<label for="email">Email</label><input id="email" type="email" autocomplete="username">' +
      '<label for="password">Password</label><input id="password" type="password" autocomplete="current-password">' +
      '<p class="msg" id="login-msg">' + esc(why) + '</p><button class="primary" type="submit">Sign in</button></form></section>';
    $('login-form').onsubmit = function (e) {
      e.preventDefault();
      api('POST', '/api/login', { email: val('email'), password: val('password') }).then(function (r) {
        if (r.status === 200) location.href = param('next') || '/';
        else $('login-msg').textContent = r.data.error;
      });
    };
  }
  function join() {
    var code = param('code') || '';
    api('GET', '/api/invites/' + encodeURIComponent(code)).then(function (r) {
      if (r.status !== 200) {
        main.innerHTML = '<section class="card narrow"><h1>Invite</h1><p class="msg" role="alert">' + esc(r.data.error) + '</p></section>';
        return;
      }
      var i = r.data.invite;
      main.innerHTML = '<section class="card narrow"><h1>Join ' + esc(i.org_name) + '</h1><p id="join-who">' + esc(i.by_name) +
        ' invited ' + esc(i.email) + ' as ' + esc(i.role_name) + '.</p><form id="join-form"><input type="hidden" id="j-role" value="' +
        esc(param('role') || i.role) + '"><label for="j-name">Your name</label><input id="j-name" autocomplete="name">' +
        '<label for="j-password">Choose a password</label><input id="j-password" type="password" autocomplete="new-password">' +
        '<p class="msg" id="j-msg"></p><button class="primary" type="submit">Join ' + esc(i.org_name) + '</button></form></section>';
      $('join-form').onsubmit = function (e) {
        e.preventDefault();
        api('POST', '/api/join', { code: code, name: val('j-name'), password: val('j-password'), role: val('j-role') }).then(function (x) {
          if (x.status === 200) location.href = '/profile'; else $('j-msg').textContent = x.data.error;
        });
      };
    });
  }

  var PAGES = { index: invoices, invoice: invoice, expenses: expenses, expense: expense, export: exportPage, team: team,
    roles: roles, profile: profile, billing: billing, payroll: payroll, audit: audit, admin: admin, policy: policy };
  if (page === 'login') { login(); return; }
  if (page === 'join') { join(); return; }
  api('GET', '/api/me').then(function (r) {
    me = r.data.user;
    csrf = r.data.csrf || '';
    if (!me) {
      location.href = '/login?' + (r.data.removed ? 'why=removed&' : '') + 'next=' + encodeURIComponent(location.pathname + location.search);
      return;
    }
    header();
    if (page === '404') {
      main.innerHTML = head('Page not found') + '<section class="card"><p>That page doesn\'t exist. <a href="/">Back to invoices</a></p></section>';
      return;
    }
    (PAGES[page] || invoices)();
  });
})();
