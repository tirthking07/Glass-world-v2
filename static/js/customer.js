/* Customer App (/customer-app) - Read-only Order Tracking & Payment History */
(function () {
  "use strict";

  const STEPS = ["Order Received", "In Progress", "Ready", "Delivered"];
  const POLL_INTERVAL_MS = 30000;

  let activeTab = "orders";
  let isFetching = false;
  let isAuthenticated = false;
  let pollTimer = null;

  const els = {
    bootView: document.getElementById("ca-boot-view"),
    authView: document.getElementById("ca-auth-view"),
    appView: document.getElementById("ca-app-view"),
    toast: document.getElementById("ca-toast"),
    authBusiness: document.getElementById("ca-auth-business"),
    headerBusiness: document.getElementById("ca-header-business"),
    headerCustomer: document.getElementById("ca-header-customer"),
    modeLogin: document.getElementById("ca-mode-login"),
    modeSignup: document.getElementById("ca-mode-signup"),
    authError: document.getElementById("ca-auth-error"),
    loginForm: document.getElementById("ca-login-form"),
    loginPhone: document.getElementById("ca-login-phone"),
    loginPin: document.getElementById("ca-login-pin"),
    loginSubmit: document.getElementById("ca-login-submit"),
    signupForm: document.getElementById("ca-signup-form"),
    signupName: document.getElementById("ca-signup-name"),
    signupPhone: document.getElementById("ca-signup-phone"),
    signupPin: document.getElementById("ca-signup-pin"),
    signupSubmit: document.getElementById("ca-signup-submit"),
    refreshBtn: document.getElementById("ca-refresh-btn"),
    logoutBtn: document.getElementById("ca-logout-btn"),
    dataError: document.getElementById("ca-data-error"),
    tabOrders: document.getElementById("ca-tab-orders"),
    tabPayments: document.getElementById("ca-tab-payments"),
    navOrders: document.getElementById("ca-nav-orders"),
    navPayments: document.getElementById("ca-nav-payments"),
    ordersCount: document.getElementById("ca-orders-count"),
    ordersList: document.getElementById("ca-orders-list"),
    sumBill: document.getElementById("ca-sum-bill"),
    sumPaid: document.getElementById("ca-sum-paid"),
    sumDueCard: document.getElementById("ca-sum-due-card"),
    sumDue: document.getElementById("ca-sum-due"),
    upiBox: document.getElementById("ca-upi-box"),
    upiBtn: document.getElementById("ca-upi-btn"),
    upiBtnText: document.getElementById("ca-upi-btn-text"),
    upiIdText: document.getElementById("ca-upi-id-text"),
    paymentsList: document.getElementById("ca-payments-list"),
  };

  function esc(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatMoney(num) {
    const val = Number(num || 0);
    return "₹" + val.toLocaleString("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: 2 });
  }

  function formatDate(isoStr) {
    if (!isoStr) return "";
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return String(isoStr);
    return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
  }

  function showToast(message, type) {
    els.toast.textContent = message;
    els.toast.className = "toast" + (type ? " is-" + type : "");
    window.clearTimeout(showToast._timer);
    showToast._timer = window.setTimeout(() => {
      els.toast.classList.add("hidden");
    }, 3000);
  }

  function setAuthError(msg) {
    if (!msg) {
      els.authError.textContent = "";
      els.authError.classList.add("hidden");
      return;
    }
    els.authError.textContent = msg;
    els.authError.classList.remove("hidden");
  }

  function setDataError(msg) {
    if (!msg) {
      els.dataError.textContent = "";
      els.dataError.classList.add("hidden");
      return;
    }
    els.dataError.textContent = msg;
    els.dataError.classList.remove("hidden");
  }

  function switchAuthMode(mode) {
    setAuthError("");
    if (mode === "signup") {
      els.modeSignup.classList.add("active");
      els.modeLogin.classList.remove("active");
      els.signupForm.classList.remove("hidden");
      els.loginForm.classList.add("hidden");
    } else {
      els.modeLogin.classList.add("active");
      els.modeSignup.classList.remove("active");
      els.loginForm.classList.remove("hidden");
      els.signupForm.classList.add("hidden");
    }
  }

  function switchTab(tab) {
    activeTab = tab;
    if (tab === "payments") {
      els.tabOrders.classList.add("hidden");
      els.tabPayments.classList.remove("hidden");
      els.navOrders.classList.remove("active");
      els.navPayments.classList.add("active");
    } else {
      els.tabPayments.classList.add("hidden");
      els.tabOrders.classList.remove("hidden");
      els.navPayments.classList.remove("active");
      els.navOrders.classList.add("active");
    }
  }

  function statusBadgeClass(status) {
    if (status === "In Progress") return "badge-progress";
    if (status === "Ready") return "badge-ready";
    if (status === "Delivered") return "badge-delivered";
    return "badge-received";
  }

  function stepIconSvg(stepIndex) {
    if (stepIndex === 0) {
      return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2"/><rect x="9" y="3" width="6" height="4" rx="1"/></svg>';
    }
    if (stepIndex === 1) {
      return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.77 1 1.51 1H21a2 2 0 1 1 0 4h-.09c-.74 0-1.25.4-1.51 1z"/></svg>';
    }
    if (stepIndex === 2) {
      return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="7.5 12 10.5 15 16.5 9"/></svg>';
    }
    return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>';
  }

  function renderStepper(currentStatus) {
    const activeIdx = Math.max(0, STEPS.indexOf(currentStatus));
    return (
      '<div class="stepper" aria-label="Order progress">' +
      STEPS.map((label, idx) => {
        let cls = "step-item";
        if (idx < activeIdx || (idx === activeIdx && currentStatus === "Delivered")) {
          cls += " done";
        } else if (idx === activeIdx) {
          cls += " current";
        }
        return (
          '<div class="' + cls + '">' +
          '<div class="step-dot">' + stepIconSvg(idx) + "</div>" +
          '<div class="step-label">' + esc(label) + "</div>" +
          "</div>"
        );
      }).join("") +
      "</div>"
    );
  }

  function renderOrders(orders) {
    els.ordersCount.textContent = orders.length ? orders.length + " total" : "";
    if (!orders || orders.length === 0) {
      els.ordersList.innerHTML =
        '<div class="card empty-state">' +
        '<svg width="44" height="44" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/></svg>' +
        "<h3>No orders yet</h3>" +
        "<p>When the shop adds an order for you, it will appear right here.</p>" +
        "</div>";
      return;
    }

    els.ordersList.innerHTML = orders
      .map((o) => {
        const dueBadge =
          Number(o.due_amount) > 0
            ? '<span class="badge badge-due">Due: ' + formatMoney(o.due_amount) + "</span>"
            : '<span class="badge badge-paid">Fully Paid</span>';

        const items = Array.isArray(o.items) && o.items.length ? o.items : [{
          category: o.category || "",
          detail: o.description || "",
          size_note: o.size_note || "",
          quantity: o.quantity || 1,
          unit: o.unit || "pcs",
        }];
        const isMulti = items.length > 1;
        const itemsHtml =
          '<div class="order-items-list">' +
          items
            .map((it) => {
              const catChip =
                it.category && (isMulti || it.category !== o.category)
                  ? '<span class="badge badge-cat">' + esc(it.category) + "</span>"
                  : "";
              const sizeText = it.size_note ? "<span>Size: <strong>" + esc(it.size_note) + "</strong></span>" : "";
              return (
                '<div class="order-item-pill">' +
                '<div class="order-item-main">' + esc(it.detail) + "</div>" +
                '<div class="order-item-sub">' +
                catChip +
                "<span>Qty: <strong>" + esc(it.quantity) + " " + esc(it.unit || "pcs") + "</strong></span>" +
                sizeText +
                "</div>" +
                "</div>"
              );
            })
            .join("") +
          "</div>";

        const catBadge = o.category ? '<span class="badge badge-cat">' + esc(o.category) + "</span>" : "";
        const slipDate = o.order_date ? formatDate(o.order_date + "T00:00:00") : formatDate(o.created_at);
        const deliveryParts = [o.expected_date ? formatDate(o.expected_date + "T00:00:00") : "", o.delivery_slot || ""].filter(Boolean);
        const deliveryText = deliveryParts.length ? deliveryParts.join(" • ") : "";

        return (
          '<article class="card">' +
          '<div class="order-head">' +
          "<div>" +
          '<div class="order-num">#' + esc(o.order_number) + "</div>" +
          '<div class="order-date">Order Date: ' + esc(slipDate) + "</div>" +
          "</div>" +
          '<div style="display:flex;flex-direction:column;align-items:flex-end;gap:4px;">' +
          '<span class="badge ' + statusBadgeClass(o.status) + '">' + esc(o.status) + "</span>" +
          catBadge +
          "</div>" +
          "</div>" +
          renderStepper(o.status) +
          itemsHtml +
          '<div class="order-meta">' +
          "<span>Total: <strong>" + formatMoney(o.total_amount) + "</strong></span>" +
          "<span>Paid: <strong>" + formatMoney(o.paid_amount) + "</strong></span>" +
          dueBadge +
          (deliveryText ? "<span>Delivery: <strong>" + esc(deliveryText) + "</strong></span>" : "") +
          "</div>" +
          (o.notes ? '<div class="order-notes">Note: ' + esc(o.notes) + "</div>" : "") +
          '<div class="bill-btn-row">' +
          '<a class="btn btn-sm btn-secondary" href="/bill/' + o.id + '?as=customer">View Bill</a>' +
          '<a class="btn btn-sm btn-primary" href="/bill/' + o.id + '?as=customer&download=1">Download Bill</a>' +
          "</div>" +
          "</article>"
        );
      })
      .join("");
  }

  function renderLedger(summary, upiLink, business, ledger) {
    const bill = Number(summary?.total_billed ?? summary?.total_bill ?? 0);
    const paid = Number(summary?.total_paid || 0);
    const due = Number(summary?.pending_due || 0);

    els.sumBill.textContent = formatMoney(bill);
    els.sumPaid.textContent = formatMoney(paid);
    els.sumDue.textContent = formatMoney(due);

    if (due > 0) {
      els.sumDueCard.classList.remove("is-clear");
      els.sumDueCard.classList.add("is-due");
    } else {
      els.sumDueCard.classList.remove("is-due");
      els.sumDueCard.classList.add("is-clear");
    }

    if (due > 0 && upiLink) {
      els.upiBox.classList.remove("hidden");
      els.upiBtn.href = upiLink;
      els.upiBtnText.textContent = "Pay " + formatMoney(due) + " via UPI";
      els.upiIdText.textContent = business && business.upi_id ? "UPI ID: " + business.upi_id : "";
    } else {
      els.upiBox.classList.add("hidden");
      els.upiBtn.href = "#";
    }

    if (!ledger || ledger.length === 0) {
      els.paymentsList.innerHTML =
        '<div class="empty-state" style="padding:20px 10px;">' +
        "<h3>No ledger entries yet</h3>" +
        "<p>Your order bills and payments will appear here.</p>" +
        "</div>";
      return;
    }

    els.paymentsList.innerHTML = ledger
      .map((entry) => {
        const isDebit = entry.direction === "debit";
        const typeBadge = isDebit
          ? '<span class="badge badge-due">Order Bill</span>'
          : '<span class="badge badge-paid">Payment</span>';
        const modePill = entry.mode ? ' <span class="mode-pill">' + esc(entry.mode) + "</span>" : "";
        const subText = isDebit ? entry.description : entry.note;
        const amtClass = isDebit ? "ledger-amt-debit" : "ledger-amt-credit";
        const amtPrefix = isDebit ? "+" : "-";
        const bal = Number(entry.running_balance || 0);

        return (
          '<div class="ledger-entry">' +
          '<div style="min-width:0;">' +
          '<div style="display:flex;flex-wrap:wrap;align-items:center;gap:6px;">' +
          typeBadge +
          '<strong style="font-size:0.96rem;">' + esc(entry.order_number) + "</strong>" +
          modePill +
          "</div>" +
          '<div class="order-date" style="margin-top:4px;">' +
          esc(formatDate(entry.created_at)) +
          (subText ? " &bull; " + esc(subText) : "") +
          "</div>" +
          "</div>" +
          "<div>" +
          '<div class="' + amtClass + '">' + amtPrefix + formatMoney(entry.amount) + "</div>" +
          '<div class="ledger-bal">Bal: ' + formatMoney(bal) + "</div>" +
          "</div>" +
          "</div>"
        );
      })
      .join("");
  }

  async function apiJson(url, options) {
    const res = await fetch(url, {
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(data.error || "Something went wrong. Please try again.");
      err.status = res.status;
      throw err;
    }
    return data;
  }

  async function loadDashboard(showFeedback) {
    if (isFetching) return;
    isFetching = true;
    els.refreshBtn.classList.add("spinning");
    setDataError("");

    try {
      const data = await apiJson("/api/customer/dashboard");
      if (data.business && data.business.business_name) {
        els.headerBusiness.textContent = data.business.business_name;
        els.authBusiness.textContent = data.business.business_name;
        document.title = data.business.business_name + " - My Orders & Payments";
      }
      if (data.customer) {
        els.headerCustomer.textContent = data.customer.name + " • " + data.customer.phone;
      }
      renderOrders(data.orders || []);
      renderLedger(data.summary || {}, data.upi_link || "", data.business || {}, data.ledger || []);
      if (showFeedback) {
        showToast("Updated", "success");
      }
    } catch (err) {
      if (err.status === 401) {
        enterAuthState();
      } else {
        setDataError(err.message || "Could not load data. Tap Refresh to try again.");
      }
    } finally {
      isFetching = false;
      els.refreshBtn.classList.remove("spinning");
    }
  }

  function startPolling() {
    stopPolling();
    pollTimer = window.setInterval(() => {
      if (isAuthenticated && document.visibilityState === "visible") {
        loadDashboard(false);
      }
    }, POLL_INTERVAL_MS);
  }

  function stopPolling() {
    if (pollTimer) {
      window.clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function enterAuthState() {
    isAuthenticated = false;
    stopPolling();
    els.bootView.classList.add("hidden");
    els.appView.classList.add("hidden");
    els.authView.classList.remove("hidden");
  }

  async function enterAppState(customer, business) {
    isAuthenticated = true;
    if (business && business.business_name) {
      els.headerBusiness.textContent = business.business_name;
    }
    if (customer) {
      els.headerCustomer.textContent = customer.name + " • " + customer.phone;
    }
    els.bootView.classList.add("hidden");
    els.authView.classList.add("hidden");
    els.appView.classList.remove("hidden");
    switchTab(activeTab);
    await loadDashboard(false);
    startPolling();
  }

  async function bootstrap() {
    try {
      const me = await apiJson("/api/customer/me");
      if (me.business && me.business.business_name) {
        els.authBusiness.textContent = me.business.business_name;
        els.headerBusiness.textContent = me.business.business_name;
      }
      if (me.authenticated && me.customer) {
        await enterAppState(me.customer, me.business);
      } else {
        enterAuthState();
      }
    } catch (err) {
      enterAuthState();
      setAuthError("Could not connect to server. Please check internet and retry.");
    }
  }

  // Event listeners
  els.modeLogin.addEventListener("click", () => switchAuthMode("login"));
  els.modeSignup.addEventListener("click", () => switchAuthMode("signup"));
  els.navOrders.addEventListener("click", () => switchTab("orders"));
  els.navPayments.addEventListener("click", () => switchTab("payments"));
  els.refreshBtn.addEventListener("click", () => loadDashboard(true));

  els.loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    setAuthError("");
    els.loginSubmit.disabled = true;
    els.loginSubmit.textContent = "Logging in...";
    try {
      const data = await apiJson("/api/customer/login", {
        method: "POST",
        body: JSON.stringify({
          phone: els.loginPhone.value,
          pin: els.loginPin.value,
        }),
      });
      els.loginPin.value = "";
      await enterAppState(data.customer, data.business);
    } catch (err) {
      setAuthError(err.message || "Login failed.");
    } finally {
      els.loginSubmit.disabled = false;
      els.loginSubmit.textContent = "Login to My Orders";
    }
  });

  els.signupForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    setAuthError("");
    els.signupSubmit.disabled = true;
    els.signupSubmit.textContent = "Creating account...";
    try {
      const data = await apiJson("/api/customer/signup", {
        method: "POST",
        body: JSON.stringify({
          name: els.signupName.value,
          phone: els.signupPhone.value,
          pin: els.signupPin.value,
        }),
      });
      els.signupPin.value = "";
      await enterAppState(data.customer, data.business);
      showToast("Account created!", "success");
    } catch (err) {
      setAuthError(err.message || "Signup failed.");
    } finally {
      els.signupSubmit.disabled = false;
      els.signupSubmit.textContent = "Create Account & View Orders";
    }
  });

  els.logoutBtn.addEventListener("click", async () => {
    try {
      await apiJson("/api/customer/logout", { method: "POST" });
    } catch (_) {
      // Ignore logout network errors and reset local state
    } finally {
      enterAuthState();
    }
  });

  document.addEventListener("visibilitychange", () => {
    if (isAuthenticated && document.visibilityState === "visible") {
      loadDashboard(false);
    }
  });

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  bootstrap();
})();
