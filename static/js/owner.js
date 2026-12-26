/* Owner Console (/owner-app) - Orders, Payments, Customers & Settings */
(function () {
  "use strict";

  const POLL_INTERVAL_MS = 30000;
  const STATUS_FLOW = {
    "Order Received": { next: "In Progress", label: "Mark In Progress", btnClass: "btn-amber" },
    "In Progress": { next: "Ready", label: "Mark Ready", btnClass: "btn-primary" },
    Ready: { next: "Delivered", label: "Mark Delivered", btnClass: "btn-success" },
  };
  const ALL_STATUSES = ["Order Received", "In Progress", "Ready", "Delivered"];
  const CATEGORIES = [
    "Toughened (Tuff)",
    "Frosting / Acid",
    "Fluted / Reeding",
    "Grey / Tinted / Reflective",
    "Mirror",
    "JobWork",
    "Other",
  ];

  function createEmptyItem() {
    return {
      category: "Toughened (Tuff)",
      customCategory: "",
      detail: "",
      size_note: "",
      quantity: 1,
      unit: "pcs",
    };
  }

  let state = {
    authenticated: false,
    activeTab: "orders",
    orderFilter: "all",
    customerMode: "existing",
    orders: [],
    customers: [],
    settings: {},
    nextOrderNumber: "ORD-1001",
    orderNumberEdited: false,
    formItems: [createEmptyItem()],
    activeLedgerCustomerId: null,
    isFetching: false,
    pollTimer: null,
  };

  const els = {
    bootView: document.getElementById("oc-boot-view"),
    authView: document.getElementById("oc-auth-view"),
    appView: document.getElementById("oc-app-view"),
    toast: document.getElementById("oc-toast"),
    authBusiness: document.getElementById("oc-auth-business"),
    headerBusiness: document.getElementById("oc-header-business"),
    authError: document.getElementById("oc-auth-error"),
    loginForm: document.getElementById("oc-login-form"),
    loginUsername: document.getElementById("oc-login-username"),
    loginPin: document.getElementById("oc-login-pin"),
    loginSubmit: document.getElementById("oc-login-submit"),
    refreshBtn: document.getElementById("oc-refresh-btn"),
    logoutBtn: document.getElementById("oc-logout-btn"),
    dataError: document.getElementById("oc-data-error"),
    statActive: document.getElementById("oc-stat-active"),
    statReady: document.getElementById("oc-stat-ready"),
    statCollected: document.getElementById("oc-stat-collected"),
    statDue: document.getElementById("oc-stat-due"),
    tabOrders: document.getElementById("oc-tab-orders"),
    tabNewOrder: document.getElementById("oc-tab-new-order"),
    tabCustomers: document.getElementById("oc-tab-customers"),
    tabSettings: document.getElementById("oc-tab-settings"),
    ordersSearch: document.getElementById("oc-orders-search"),
    ordersFilters: document.getElementById("oc-orders-filters"),
    ordersList: document.getElementById("oc-orders-list"),
    custModeExisting: document.getElementById("oc-cust-mode-existing"),
    custModeNew: document.getElementById("oc-cust-mode-new"),
    existingCustWrap: document.getElementById("oc-existing-cust-wrap"),
    newCustWrap: document.getElementById("oc-new-cust-wrap"),
    customerSearch: document.getElementById("oc-customer-search"),
    customerPicker: document.getElementById("oc-customer-picker"),
    selectedCustomerId: document.getElementById("oc-selected-customer-id"),
    newCustName: document.getElementById("oc-new-cust-name"),
    newCustPhone: document.getElementById("oc-new-cust-phone"),
    newCustPin: document.getElementById("oc-new-cust-pin"),
    newOrderForm: document.getElementById("oc-new-order-form"),
    orderNumber: document.getElementById("oc-order-number"),
    orderDate: document.getElementById("oc-order-date"),
    itemsContainer: document.getElementById("oc-items-container"),
    addItemBtn: document.getElementById("oc-add-item-btn"),
    orderTotal: document.getElementById("oc-order-total"),
    orderAdvance: document.getElementById("oc-order-advance"),
    orderAdvMode: document.getElementById("oc-order-adv-mode"),
    orderExpected: document.getElementById("oc-order-expected"),
    orderNotes: document.getElementById("oc-order-notes"),
    createOrderBtn: document.getElementById("oc-create-order-btn"),
    customersSearch: document.getElementById("oc-customers-search"),
    customersList: document.getElementById("oc-customers-list"),
    openAddCustomer: document.getElementById("oc-open-add-customer"),
    settingsForm: document.getElementById("oc-settings-form"),
    setBusiness: document.getElementById("oc-set-business"),
    setPhone: document.getElementById("oc-set-phone"),
    setUpi: document.getElementById("oc-set-upi"),
    setUsername: document.getElementById("oc-set-username"),
    setPin: document.getElementById("oc-set-pin"),
    saveSettingsBtn: document.getElementById("oc-save-settings-btn"),
    payModal: document.getElementById("oc-payment-modal"),
    payClose: document.getElementById("oc-pay-close"),
    payOrderInfo: document.getElementById("oc-pay-order-info"),
    payForm: document.getElementById("oc-payment-form"),
    payOrderId: document.getElementById("oc-pay-order-id"),
    payAmount: document.getElementById("oc-pay-amount"),
    payMode: document.getElementById("oc-pay-mode"),
    payDate: document.getElementById("oc-pay-date"),
    payNote: document.getElementById("oc-pay-note"),
    paySubmit: document.getElementById("oc-pay-submit"),
    addCustModal: document.getElementById("oc-add-customer-modal"),
    addCustClose: document.getElementById("oc-add-cust-close"),
    addCustForm: document.getElementById("oc-add-customer-form"),
    addCustName: document.getElementById("oc-add-cust-name"),
    addCustPhone: document.getElementById("oc-add-cust-phone"),
    addCustPin: document.getElementById("oc-add-cust-pin"),
    addCustSubmit: document.getElementById("oc-add-cust-submit"),
    resetPinModal: document.getElementById("oc-reset-pin-modal"),
    resetPinClose: document.getElementById("oc-reset-pin-close"),
    resetPinLabel: document.getElementById("oc-reset-pin-label"),
    resetPinForm: document.getElementById("oc-reset-pin-form"),
    resetPinCustId: document.getElementById("oc-reset-pin-cust-id"),
    resetPinInput: document.getElementById("oc-reset-pin-input"),
    resetPinSubmit: document.getElementById("oc-reset-pin-submit"),
    ledgerModal: document.getElementById("oc-ledger-modal"),
    ledgerClose: document.getElementById("oc-ledger-close"),
    ledgerTitle: document.getElementById("oc-ledger-title"),
    ledgerSub: document.getElementById("oc-ledger-sub"),
    ledgerBilled: document.getElementById("oc-ledger-billed"),
    ledgerPaid: document.getElementById("oc-ledger-paid"),
    ledgerDueCard: document.getElementById("oc-ledger-due-card"),
    ledgerDue: document.getElementById("oc-ledger-due"),
    ledgerAadhaarPanel: document.getElementById("oc-ledger-aadhaar-panel"),
    ledgerAadhaarRef: document.getElementById("oc-ledger-aadhaar-ref"),
    ledgerAadhaarMeta: document.getElementById("oc-ledger-aadhaar-meta"),
    ledgerAadhaarBadge: document.getElementById("oc-ledger-aadhaar-badge"),
    ledgerAadhaarActions: document.getElementById("oc-ledger-aadhaar-actions"),
    aadhaarVerifyBtn: document.getElementById("oc-aadhaar-verify-btn"),
    aadhaarRejectBtn: document.getElementById("oc-aadhaar-reject-btn"),
    ledgerStatementBtn: document.getElementById("oc-ledger-statement-btn"),
    ledgerBody: document.getElementById("oc-ledger-body"),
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

  function todayIsoDate() {
    try {
      const parts = new Intl.DateTimeFormat("en-CA", {
        timeZone: "Asia/Kolkata",
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
      }).formatToParts(new Date());
      const y = parts.find((p) => p.type === "year")?.value;
      const m = parts.find((p) => p.type === "month")?.value;
      const d = parts.find((p) => p.type === "day")?.value;
      if (y && m && d) return `${y}-${m}-${d}`;
    } catch (_) {
      // Fallback to local clock if Intl timezone is unavailable
    }
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    const d = String(now.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }

  function showToast(message, type) {
    els.toast.textContent = message;
    els.toast.className = "toast" + (type ? " is-" + type : "");
    window.clearTimeout(showToast._timer);
    showToast._timer = window.setTimeout(() => {
      els.toast.classList.add("hidden");
    }, 3200);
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

  async function apiJson(url, options) {
    const res = await fetch(url, {
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(data.error || "Request failed. Please try again.");
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function switchTab(tab) {
    state.activeTab = tab;
    const tabs = {
      orders: els.tabOrders,
      "new-order": els.tabNewOrder,
      customers: els.tabCustomers,
      settings: els.tabSettings,
    };
    Object.keys(tabs).forEach((key) => {
      tabs[key].classList.toggle("hidden", key !== tab);
    });
    document.querySelectorAll(".bottom-nav .nav-tab").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tab);
    });
  }

  function setCustomerMode(mode) {
    state.customerMode = mode;
    els.custModeExisting.classList.toggle("active", mode === "existing");
    els.custModeNew.classList.toggle("active", mode === "new");
    els.existingCustWrap.classList.toggle("hidden", mode !== "existing");
    els.newCustWrap.classList.toggle("hidden", mode !== "new");
  }

  function statusBadgeClass(status) {
    if (status === "In Progress") return "badge-progress";
    if (status === "Ready") return "badge-ready";
    if (status === "Delivered") return "badge-delivered";
    return "badge-received";
  }

  function buildWhatsAppUrl(order) {
    const phoneDigits = String(order.customer_phone || "").replace(/\D/g, "");
    const waPhone = phoneDigits.length === 10 ? "91" + phoneDigits : phoneDigits;
    const business = state.settings.business_name || "Our Shop";
    const due = Number(order.due_amount || 0);
    const msg =
      due > 0
        ? `Hello ${order.customer_name}, reminder from ${business} regarding Order ${order.order_number} (${order.description}). Pending amount: ₹${due.toFixed(2)}. Thank you!`
        : `Hello ${order.customer_name}, update from ${business}: your Order ${order.order_number} (${order.description}) is ${order.status}. Thank you!`;
    return `https://wa.me/${waPhone}?text=${encodeURIComponent(msg)}`;
  }

  function renderSummary(summary) {
    els.statActive.textContent = String(summary.active_orders || 0);
    els.statReady.textContent = String(summary.ready_orders || 0);
    els.statCollected.textContent = formatMoney(summary.total_collected || 0);
    els.statDue.textContent = formatMoney(summary.total_pending_due || 0);
  }

  function renderOrders() {
    const query = (els.ordersSearch.value || "").trim().toLowerCase();
    const filter = state.orderFilter;

    const filtered = state.orders.filter((o) => {
      if (filter === "active" && o.status === "Delivered") return false;
      if (filter === "due" && Number(o.due_amount) <= 0) return false;
      if (ALL_STATUSES.includes(filter) && o.status !== filter) return false;

      if (query) {
        const itemsText = (o.items || [])
          .map((it) => `${it.category || ""} ${it.detail || ""} ${it.size_note || ""}`)
          .join(" ");
        const hay = `${o.order_number} ${o.category || ""} ${o.customer_name || ""} ${o.customer_phone || ""} ${o.description || ""} ${o.size_note || ""} ${itemsText}`.toLowerCase();
        if (!hay.includes(query)) return false;
      }
      return true;
    });

    if (filtered.length === 0) {
      els.ordersList.innerHTML =
        '<div class="card empty-state">' +
        "<h3>" + (state.orders.length === 0 ? "No orders yet" : "No matching orders") + "</h3>" +
        "<p>" + (state.orders.length === 0 ? "Tap New Order below to create your first order." : "Try clearing your search or status filter.") + "</p>" +
        "</div>";
      return;
    }

    els.ordersList.innerHTML = filtered
      .map((o) => {
        const due = Number(o.due_amount || 0);
        const flow = STATUS_FLOW[o.status];
        const advanceBtn = flow
          ? '<button type="button" class="btn btn-sm ' + flow.btnClass + ' full-span oc-advance-btn" data-id="' + o.id + '" data-next="' + esc(flow.next) + '">' + esc(flow.label) + "</button>"
          : "";

        const payBtn =
          due > 0
            ? '<button type="button" class="btn btn-sm btn-secondary oc-pay-open-btn" data-id="' + o.id + '">Record Payment</button>'
            : '<button type="button" class="btn btn-sm btn-secondary" disabled>Fully Paid</button>';

        const waBtn =
          '<a class="btn btn-sm btn-whatsapp" target="_blank" rel="noopener noreferrer" href="' +
          esc(buildWhatsAppUrl(o)) +
          '">WhatsApp</a>';

        const statusOptions = ALL_STATUSES.map(
          (st) => '<option value="' + esc(st) + '"' + (st === o.status ? " selected" : "") + ">" + esc(st) + "</option>"
        ).join("");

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
        const deliveryText = o.expected_date ? formatDate(o.expected_date + "T00:00:00") : "";

        return (
          '<article class="card">' +
          '<div class="order-head">' +
          "<div>" +
          '<div class="order-num">#' + esc(o.order_number) + " &bull; " + esc(o.customer_name) + "</div>" +
          '<div class="order-date">' + esc(o.customer_phone) + " &bull; Order Date: " + esc(slipDate) + "</div>" +
          "</div>" +
          '<div style="display:flex;flex-direction:column;align-items:flex-end;gap:4px;">' +
          '<span class="badge ' + statusBadgeClass(o.status) + '">' + esc(o.status) + "</span>" +
          catBadge +
          "</div>" +
          "</div>" +
          itemsHtml +
          '<div class="order-meta">' +
          "<span>Total: <strong>" + formatMoney(o.total_amount) + "</strong></span>" +
          "<span>Paid: <strong style='color:var(--green);'>" + formatMoney(o.paid_amount) + "</strong></span>" +
          '<span class="badge ' + (due > 0 ? "badge-due" : "badge-paid") + '">' +
          (due > 0 ? "Due: " + formatMoney(due) : "Paid") +
          "</span>" +
          (deliveryText ? "<span>Delivery: <strong>" + esc(deliveryText) + "</strong></span>" : "") +
          "</div>" +
          (o.notes ? '<div class="order-notes">Note: ' + esc(o.notes) + "</div>" : "") +
          '<div class="oc-order-actions">' +
          advanceBtn +
          payBtn +
          waBtn +
          '<a class="btn btn-sm btn-secondary" href="/bill/' + o.id + '?as=owner">View Bill</a>' +
          '<a class="btn btn-sm btn-primary" href="/bill/' + o.id + '?as=owner&download=1">Download Bill</a>' +
          '<div class="full-span" style="display:flex;align-items:center;gap:8px;margin-top:2px;">' +
          '<label for="oc-status-sel-' + o.id + '" style="font-size:0.84rem;font-weight:700;color:var(--text-muted);white-space:nowrap;">Change status:</label>' +
          '<select id="oc-status-sel-' + o.id + '" class="select oc-status-select" data-id="' + o.id + '" style="min-height:40px;padding:6px 10px;font-size:0.9rem;">' +
          statusOptions +
          "</select>" +
          "</div>" +
          "</div>" +
          "</article>"
        );
      })
      .join("");
  }

  function renderCustomerPicker() {
    const query = (els.customerSearch.value || "").trim().toLowerCase();
    const selectedId = String(els.selectedCustomerId.value || "");
    const list = state.customers.filter((c) => {
      if (!query) return true;
      return `${c.name} ${c.phone}`.toLowerCase().includes(query);
    });

    if (list.length === 0) {
      els.customerPicker.innerHTML =
        '<div style="padding:14px;color:var(--text-muted);text-align:center;">No customers found. Switch to "+ New Customer" above.</div>';
      return;
    }

    els.customerPicker.innerHTML = list
      .map((c) => {
        const isSel = String(c.id) === selectedId;
        const due = Number(c.pending_due || 0);
        return (
          '<button type="button" class="oc-customer-option' + (isSel ? " selected" : "") + '" data-id="' + c.id + '">' +
          "<span>" + esc(c.name) + " (" + esc(c.phone) + ")</span>" +
          '<span style="font-size:0.82rem;color:' + (due > 0 ? "var(--red)" : "var(--green)") + ';">' +
          (due > 0 ? "Due " + formatMoney(due) : "No due") +
          "</span>" +
          "</button>"
        );
      })
      .join("");
  }

  function aadhaarBadgeMeta(status) {
    const key = String(status || "unverified").toLowerCase();
    if (key === "verified") {
      return { label: "Verified", cls: "badge-delivered" };
    }
    if (key === "pending_review") {
      return { label: "Pending Review", cls: "badge-progress" };
    }
    return { label: "Unverified", cls: "badge-unverified" };
  }

  function renderLedgerAadhaarPanel(cust) {
    const status = String((cust && cust.aadhaar_status) || "unverified").toLowerCase();
    const last4 = (cust && cust.aadhaar_last4) || "";
    const masked = (cust && cust.aadhaar_masked) || (last4 ? "XXXX-XXXX-" + last4 : "");
    const verifiedAt = cust && cust.aadhaar_verified_at;
    const meta = aadhaarBadgeMeta(status);

    els.ledgerAadhaarBadge.textContent = meta.label;
    els.ledgerAadhaarBadge.className = "badge " + meta.cls;

    if (masked) {
      els.ledgerAadhaarRef.textContent = masked;
      if (status === "verified" && verifiedAt) {
        els.ledgerAadhaarMeta.textContent = "Verified on " + formatDate(verifiedAt);
      } else if (status === "pending_review") {
        els.ledgerAadhaarMeta.textContent = "Submitted by customer — please review";
      } else {
        els.ledgerAadhaarMeta.textContent = "Marked for re-check";
      }
      els.ledgerAadhaarActions.classList.remove("hidden");
      els.aadhaarVerifyBtn.disabled = status === "verified";
      els.aadhaarRejectBtn.disabled = false;
    } else {
      els.ledgerAadhaarRef.textContent = "Not submitted yet";
      els.ledgerAadhaarMeta.textContent = "Customer can submit last 4 digits or hashed ID in the Customer App.";
      els.ledgerAadhaarActions.classList.add("hidden");
    }
  }

  function renderCustomersList() {
    const query = (els.customersSearch.value || "").trim().toLowerCase();
    const list = state.customers.filter((c) => {
      if (!query) return true;
      return `${c.name} ${c.phone}`.toLowerCase().includes(query);
    });

    if (list.length === 0) {
      els.customersList.innerHTML =
        '<div class="card empty-state">' +
        "<h3>" + (state.customers.length === 0 ? "No customers yet" : "No matching customers") + "</h3>" +
        "<p>Add a customer using the button above or when creating an order.</p>" +
        "</div>";
      return;
    }

    els.customersList.innerHTML = list
      .map((c) => {
        const due = Number(c.pending_due || 0);
        const aMeta = aadhaarBadgeMeta(c.aadhaar_status);
        const masked = c.aadhaar_masked || (c.aadhaar_last4 ? "XXXX-XXXX-" + c.aadhaar_last4 : "");
        const aRef = masked ? " &bull; Aadhaar: " + esc(masked) : "";
        return (
          '<article class="card">' +
          '<div class="order-head">' +
          "<div>" +
          '<div class="order-num">' + esc(c.name) + "</div>" +
          '<div class="order-date">' + esc(c.phone) + " &bull; " + esc(c.order_count) + " order(s)" + aRef + "</div>" +
          "</div>" +
          '<div style="display:flex;flex-direction:column;align-items:flex-end;gap:4px;">' +
          '<span class="badge ' + (due > 0 ? "badge-due" : "badge-paid") + '">' +
          (due > 0 ? "Due: " + formatMoney(due) : "No Dues") +
          "</span>" +
          '<span class="badge ' + aMeta.cls + '">Aadhaar: ' + esc(aMeta.label) + "</span>" +
          "</div>" +
          "</div>" +
          '<div class="order-meta" style="margin-top:10px;">' +
          "<span>Billed: <strong>" + formatMoney(c.total_billed) + "</strong></span>" +
          "<span>Paid: <strong style='color:var(--green);'>" + formatMoney(c.total_paid) + "</strong></span>" +
          "</div>" +
          '<div class="oc-order-actions">' +
          '<button type="button" class="btn btn-sm btn-primary full-span oc-view-ledger-btn" data-id="' + c.id + '">View Ledger &amp; KYC</button>' +
          '<button type="button" class="btn btn-sm btn-secondary oc-cust-orders-btn" data-phone="' + esc(c.phone) + '">View Orders</button>' +
          '<button type="button" class="btn btn-sm btn-secondary oc-reset-pin-btn" data-id="' + c.id + '" data-name="' + esc(c.name) + '">Reset 4-Digit PIN</button>' +
          "</div>" +
          "</article>"
        );
      })
      .join("");
  }

  function populateSettingsForm(settings) {
    els.setBusiness.value = settings.business_name || "";
    els.setPhone.value = settings.phone || "";
    els.setUpi.value = settings.upi_id || "";
    els.setUsername.value = settings.owner_username || "admin";
    els.setPin.value = "";
  }

  async function loadDashboard(showFeedback) {
    if (state.isFetching) return;
    state.isFetching = true;
    els.refreshBtn.classList.add("spinning");
    setDataError("");

    try {
      const data = await apiJson("/api/owner/dashboard");
      state.orders = data.orders || [];
      state.customers = data.customers || [];
      state.settings = data.settings || {};
      if (data.next_order_number) {
        state.nextOrderNumber = data.next_order_number;
      }
      if (!state.orderNumberEdited && els.orderNumber) {
        els.orderNumber.value = state.nextOrderNumber;
      }
      if (els.orderDate && !els.orderDate.value) {
        els.orderDate.value = todayIsoDate();
      }

      if (state.settings.business_name) {
        els.headerBusiness.textContent = state.settings.business_name;
        els.authBusiness.textContent = state.settings.business_name;
        document.title = state.settings.business_name + " - Owner Console";
      }

      renderSummary(data.summary || {});
      renderOrders();
      renderCustomerPicker();
      renderCustomersList();
      populateSettingsForm(state.settings);

      if (showFeedback) {
        showToast("Refreshed", "success");
      }
    } catch (err) {
      if (err.status === 401) {
        enterAuthState();
      } else {
        setDataError(err.message || "Could not load dashboard. Tap Refresh to retry.");
      }
    } finally {
      state.isFetching = false;
      els.refreshBtn.classList.remove("spinning");
    }
  }

  function startPolling() {
    stopPolling();
    state.pollTimer = window.setInterval(() => {
      if (state.authenticated && document.visibilityState === "visible") {
        loadDashboard(false);
      }
    }, POLL_INTERVAL_MS);
  }

  function stopPolling() {
    if (state.pollTimer) {
      window.clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
  }

  function enterAuthState() {
    state.authenticated = false;
    stopPolling();
    els.bootView.classList.add("hidden");
    els.appView.classList.add("hidden");
    els.authView.classList.remove("hidden");
  }

  function renderFormItems() {
    els.itemsContainer.innerHTML = state.formItems
      .map((item, idx) => {
        const chipsHtml = CATEGORIES.map((cat) => {
          const active = item.category === cat ? " active" : "";
          return '<button type="button" class="tap-chip oc-item-cat-chip' + active + '" data-idx="' + idx + '" data-cat="' + esc(cat) + '">' + esc(cat) + "</button>";
        }).join("");

        const showCustom = item.category === "Other";
        const removeBtn =
          state.formItems.length > 1
            ? '<button type="button" class="oc-remove-item-btn" data-idx="' + idx + '">Remove</button>'
            : "";

        return (
          '<div class="oc-item-card" data-idx="' + idx + '">' +
          '<div class="oc-item-head">' +
          '<span class="oc-item-title">Item #' + (idx + 1) + "</span>" +
          removeBtn +
          "</div>" +
          '<div class="field">' +
          "<label>Category / Glass Type</label>" +
          '<div class="tap-chips">' + chipsHtml + "</div>" +
          '<input type="text" class="input oc-item-custom-cat' + (showCustom ? "" : " hidden") + '" data-idx="' + idx + '" value="' + esc(item.customCategory) + '" placeholder="Type custom glass category" style="margin-top:8px;">' +
          "</div>" +
          '<div class="field">' +
          '<label for="oc-item-detail-' + idx + '">Order Detail</label>' +
          '<input id="oc-item-detail-' + idx + '" type="text" class="input oc-item-detail" data-idx="' + idx + '" value="' + esc(item.detail) + '" placeholder="e.g., 12mm Tuff frosting, 5mm grey small fluted" required>' +
          "</div>" +
          '<div class="form-row">' +
          '<div class="field" style="margin-bottom:0;">' +
          '<label for="oc-item-size-' + idx + '">Size / Dimensions (optional)</label>' +
          '<input id="oc-item-size-' + idx + '" type="text" class="input oc-item-size" data-idx="' + idx + '" value="' + esc(item.size_note) + '" placeholder="e.g., 36 x 72 inch">' +
          "</div>" +
          '<div class="field" style="margin-bottom:0;">' +
          '<label for="oc-item-qty-' + idx + '">Quantity</label>' +
          '<div class="qty-wrap">' +
          '<input id="oc-item-qty-' + idx + '" type="number" min="1" step="1" inputmode="numeric" class="input oc-item-qty" data-idx="' + idx + '" value="' + esc(item.quantity) + '" required>' +
          '<span class="qty-unit-badge">pcs</span>' +
          "</div>" +
          "</div>" +
          "</div>" +
          "</div>"
        );
      })
      .join("");
  }

  function resetNewOrderFormState() {
    els.newOrderForm.reset();
    els.selectedCustomerId.value = "";
    state.orderNumberEdited = false;
    els.orderNumber.value = state.nextOrderNumber || "";
    els.orderDate.value = todayIsoDate();
    state.formItems = [createEmptyItem()];
    renderFormItems();
    setCustomerMode("existing");
  }

  async function enterAppState() {
    state.authenticated = true;
    els.bootView.classList.add("hidden");
    els.authView.classList.add("hidden");
    els.appView.classList.remove("hidden");
    els.orderDate.value = todayIsoDate();
    renderFormItems();
    switchTab(state.activeTab);
    await loadDashboard(false);
    startPolling();
  }

  async function bootstrap() {
    try {
      const me = await apiJson("/api/owner/me");
      if (me.business && me.business.business_name) {
        els.authBusiness.textContent = me.business.business_name;
        els.headerBusiness.textContent = me.business.business_name;
      }
      if (me.authenticated) {
        await enterAppState();
      } else {
        enterAuthState();
      }
    } catch (_) {
      enterAuthState();
      setAuthError("Could not connect to server.");
    }
  }

  async function updateOrderStatus(orderId, newStatus) {
    try {
      await apiJson(`/api/owner/orders/${orderId}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status: newStatus }),
      });
      showToast("Status updated to " + newStatus, "success");
      await loadDashboard(false);
    } catch (err) {
      showToast(err.message || "Could not update status", "error");
    }
  }

  function openPaymentModal(orderId) {
    const order = state.orders.find((o) => o.id === Number(orderId));
    if (!order) return;
    els.payOrderId.value = String(order.id);
    els.payOrderInfo.textContent = `${order.order_number} • ${order.customer_name} • Pending Due: ${formatMoney(order.due_amount)}`;
    els.payAmount.value = String(order.due_amount);
    els.payAmount.max = String(order.due_amount);
    els.payDate.value = todayIsoDate();
    els.payNote.value = "";
    els.payModal.classList.remove("hidden");
  }

  async function openCustomerLedgerModal(customerId) {
    state.activeLedgerCustomerId = Number(customerId);
    els.ledgerTitle.textContent = "Customer Ledger";
    els.ledgerSub.textContent = "Loading...";
    els.ledgerBilled.textContent = "₹0";
    els.ledgerPaid.textContent = "₹0";
    els.ledgerDue.textContent = "₹0";
    els.ledgerDueCard.classList.remove("is-due");
    els.ledgerDueCard.classList.add("is-clear");
    renderLedgerAadhaarPanel(null);
    els.ledgerStatementBtn.href = `/owner/customers/${customerId}/statement?download=1`;
    els.ledgerBody.innerHTML = '<div style="padding:20px;text-align:center;color:var(--text-muted);font-weight:700;">Loading ledger...</div>';
    els.ledgerModal.classList.remove("hidden");

    try {
      const data = await apiJson(`/api/owner/customers/${customerId}/ledger`);
      const cust = data.customer || {};
      const sum = data.summary || {};
      const entries = data.ledger || [];
      const due = Number(sum.pending_due || 0);

      els.ledgerTitle.textContent = (cust.name || "Customer") + " — Ledger";
      els.ledgerSub.textContent = cust.phone || "";
      els.ledgerBilled.textContent = formatMoney(sum.total_billed || 0);
      els.ledgerPaid.textContent = formatMoney(sum.total_paid || 0);
      els.ledgerDue.textContent = formatMoney(due);
      els.ledgerDueCard.classList.toggle("is-due", due > 0);
      els.ledgerDueCard.classList.toggle("is-clear", due <= 0);
      renderLedgerAadhaarPanel(cust);

      if (entries.length === 0) {
        els.ledgerBody.innerHTML =
          '<div class="empty-state" style="padding:20px 10px;">' +
          "<h3>No ledger entries yet</h3>" +
          "<p>Orders and payments for this customer will show here.</p>" +
          "</div>";
        return;
      }

      els.ledgerBody.innerHTML = entries
        .map((entry) => {
          const isDebit = entry.direction === "debit";
          const typeBadge = isDebit
            ? '<span class="badge badge-due">Order Bill</span>'
            : '<span class="badge badge-paid">Payment</span>';
          const modePill = entry.mode ? ' <span class="mode-pill">' + esc(entry.mode) + "</span>" : "";
          const subText = isDebit ? entry.description : entry.note;
          const amtClass = isDebit ? "ledger-amt-debit" : "ledger-amt-credit";
          const amtPrefix = isDebit ? "+" : "-";
          return (
            '<div class="ledger-entry">' +
            '<div style="min-width:0;">' +
            '<div style="display:flex;flex-wrap:wrap;align-items:center;gap:6px;">' +
            typeBadge +
            '<strong style="font-size:0.95rem;">' + esc(entry.order_number) + "</strong>" +
            modePill +
            "</div>" +
            '<div class="order-date" style="margin-top:4px;">' +
            esc(formatDate(entry.created_at)) +
            (subText ? " &bull; " + esc(subText) : "") +
            "</div>" +
            "</div>" +
            "<div>" +
            '<div class="' + amtClass + '">' + amtPrefix + formatMoney(entry.amount) + "</div>" +
            '<div class="ledger-bal">Bal: ' + formatMoney(entry.running_balance) + "</div>" +
            "</div>" +
            "</div>"
          );
        })
        .join("");
    } catch (err) {
      els.ledgerBody.innerHTML =
        '<div class="alert-error" style="margin-bottom:0;">' +
        esc(err.message || "Could not load customer ledger.") +
        "</div>";
    }
  }

  // Event Listeners
  els.loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    setAuthError("");
    els.loginSubmit.disabled = true;
    els.loginSubmit.textContent = "Signing in...";
    try {
      await apiJson("/api/owner/login", {
        method: "POST",
        body: JSON.stringify({
          username: els.loginUsername.value,
          pin: els.loginPin.value,
        }),
      });
      els.loginPin.value = "";
      await enterAppState();
    } catch (err) {
      setAuthError(err.message || "Login failed.");
    } finally {
      els.loginSubmit.disabled = false;
      els.loginSubmit.textContent = "Open Owner Console";
    }
  });

  els.logoutBtn.addEventListener("click", async () => {
    try {
      await apiJson("/api/owner/logout", { method: "POST" });
    } catch (_) {
      // ignore
    } finally {
      enterAuthState();
    }
  });

  els.refreshBtn.addEventListener("click", () => loadDashboard(true));

  document.querySelectorAll(".bottom-nav .nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  els.ordersSearch.addEventListener("input", renderOrders);
  els.ordersFilters.addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    state.orderFilter = chip.dataset.filter;
    els.ordersFilters.querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c === chip));
    renderOrders();
  });

  els.ordersList.addEventListener("click", (e) => {
    const advBtn = e.target.closest(".oc-advance-btn");
    if (advBtn) {
      advBtn.disabled = true;
      updateOrderStatus(advBtn.dataset.id, advBtn.dataset.next);
      return;
    }
    const payBtn = e.target.closest(".oc-pay-open-btn");
    if (payBtn) {
      openPaymentModal(payBtn.dataset.id);
    }
  });

  els.ordersList.addEventListener("change", (e) => {
    const sel = e.target.closest(".oc-status-select");
    if (sel) {
      updateOrderStatus(sel.dataset.id, sel.value);
    }
  });

  els.custModeExisting.addEventListener("click", () => setCustomerMode("existing"));
  els.custModeNew.addEventListener("click", () => setCustomerMode("new"));
  els.customerSearch.addEventListener("input", renderCustomerPicker);
  els.customerPicker.addEventListener("click", (e) => {
    const opt = e.target.closest(".oc-customer-option");
    if (!opt) return;
    els.selectedCustomerId.value = opt.dataset.id;
    renderCustomerPicker();
  });

  els.orderNumber.addEventListener("input", () => {
    state.orderNumberEdited = true;
  });

  els.addItemBtn.addEventListener("click", () => {
    state.formItems.push(createEmptyItem());
    renderFormItems();
  });

  els.itemsContainer.addEventListener("click", (e) => {
    const catBtn = e.target.closest(".oc-item-cat-chip");
    if (catBtn) {
      const idx = Number(catBtn.dataset.idx);
      const cat = catBtn.dataset.cat;
      if (!state.formItems[idx]) return;
      state.formItems[idx].category = cat;
      const card = catBtn.closest(".oc-item-card");
      card.querySelectorAll(".oc-item-cat-chip").forEach((b) => b.classList.toggle("active", b === catBtn));
      const customInp = card.querySelector(".oc-item-custom-cat");
      if (customInp) {
        customInp.classList.toggle("hidden", cat !== "Other");
        if (cat === "Other") customInp.focus();
      }
      return;
    }

    const remBtn = e.target.closest(".oc-remove-item-btn");
    if (remBtn) {
      const idx = Number(remBtn.dataset.idx);
      if (state.formItems.length > 1) {
        state.formItems.splice(idx, 1);
        renderFormItems();
      }
    }
  });

  els.itemsContainer.addEventListener("input", (e) => {
    const idx = Number(e.target.dataset.idx);
    const item = state.formItems[idx];
    if (!item) return;
    if (e.target.classList.contains("oc-item-custom-cat")) {
      item.customCategory = e.target.value;
    } else if (e.target.classList.contains("oc-item-detail")) {
      item.detail = e.target.value;
    } else if (e.target.classList.contains("oc-item-size")) {
      item.size_note = e.target.value;
    } else if (e.target.classList.contains("oc-item-qty")) {
      item.quantity = Math.max(1, parseInt(e.target.value || "1", 10) || 1);
    }
  });

  els.newOrderForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const itemsPayload = state.formItems.map((item) => ({
      category:
        item.category === "Other" && item.customCategory.trim()
          ? item.customCategory.trim()
          : item.category,
      detail: item.detail,
      size_note: item.size_note,
      quantity: item.quantity,
      unit: "pcs",
    }));

    const payload = {
      order_number: els.orderNumber.value.trim(),
      order_date: els.orderDate.value,
      items: itemsPayload,
      total_amount: els.orderTotal.value,
      advance_paid: els.orderAdvance.value || 0,
      payment_mode: els.orderAdvMode.value,
      expected_date: els.orderExpected.value,
      notes: els.orderNotes.value,
    };

    if (state.customerMode === "new") {
      payload.new_customer = {
        name: els.newCustName.value,
        phone: els.newCustPhone.value,
        pin: els.newCustPin.value,
      };
    } else {
      payload.customer_id = els.selectedCustomerId.value ? Number(els.selectedCustomerId.value) : null;
    }

    els.createOrderBtn.disabled = true;
    els.createOrderBtn.textContent = "Saving Order...";
    try {
      const res = await apiJson("/api/owner/orders", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      await loadDashboard(false);
      resetNewOrderFormState();
      const pinNote = res.assigned_pin ? ` (Customer PIN: ${res.assigned_pin})` : "";
      showToast(`Order #${res.order.order_number} created${pinNote}`, "success");
      switchTab("orders");
    } catch (err) {
      showToast(err.message || "Could not create order", "error");
    } finally {
      els.createOrderBtn.disabled = false;
      els.createOrderBtn.textContent = "Save & Generate Order";
    }
  });

  els.customersSearch.addEventListener("input", renderCustomersList);
  els.customersList.addEventListener("click", (e) => {
    const ledgerBtn = e.target.closest(".oc-view-ledger-btn");
    if (ledgerBtn) {
      openCustomerLedgerModal(ledgerBtn.dataset.id);
      return;
    }
    const viewBtn = e.target.closest(".oc-cust-orders-btn");
    if (viewBtn) {
      els.ordersSearch.value = viewBtn.dataset.phone || "";
      state.orderFilter = "all";
      els.ordersFilters.querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c.dataset.filter === "all"));
      renderOrders();
      switchTab("orders");
      return;
    }
    const pinBtn = e.target.closest(".oc-reset-pin-btn");
    if (pinBtn) {
      els.resetPinCustId.value = pinBtn.dataset.id;
      els.resetPinLabel.textContent = "Set a new 4-digit PIN for " + pinBtn.dataset.name;
      els.resetPinInput.value = "";
      els.resetPinModal.classList.remove("hidden");
    }
  });

  async function reviewCustomerAadhaar(action) {
    const custId = state.activeLedgerCustomerId;
    if (!custId) return;
    els.aadhaarVerifyBtn.disabled = true;
    els.aadhaarRejectBtn.disabled = true;
    try {
      const res = await apiJson(`/api/owner/customers/${custId}/aadhaar`, {
        method: "PATCH",
        body: JSON.stringify({ action }),
      });
      renderLedgerAadhaarPanel(res.customer);
      showToast(res.message || "Verification status updated", "success");
      await loadDashboard(false);
    } catch (err) {
      showToast(err.message || "Could not update verification status", "error");
      els.aadhaarVerifyBtn.disabled = false;
      els.aadhaarRejectBtn.disabled = false;
    }
  }

  els.ledgerClose.addEventListener("click", () => els.ledgerModal.classList.add("hidden"));
  els.ledgerModal.addEventListener("click", (e) => {
    if (e.target === els.ledgerModal) els.ledgerModal.classList.add("hidden");
  });
  els.aadhaarVerifyBtn.addEventListener("click", () => reviewCustomerAadhaar("verify"));
  els.aadhaarRejectBtn.addEventListener("click", () => reviewCustomerAadhaar("reject"));

  els.payClose.addEventListener("click", () => els.payModal.classList.add("hidden"));
  els.payModal.addEventListener("click", (e) => {
    if (e.target === els.payModal) els.payModal.classList.add("hidden");
  });

  els.payForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const orderId = els.payOrderId.value;
    els.paySubmit.disabled = true;
    els.paySubmit.textContent = "Saving...";
    try {
      await apiJson(`/api/owner/orders/${orderId}/payments`, {
        method: "POST",
        body: JSON.stringify({
          amount: els.payAmount.value,
          mode: els.payMode.value,
          date: els.payDate.value,
          note: els.payNote.value,
        }),
      });
      els.payModal.classList.add("hidden");
      showToast("Payment recorded!", "success");
      await loadDashboard(false);
    } catch (err) {
      showToast(err.message || "Could not record payment", "error");
    } finally {
      els.paySubmit.disabled = false;
      els.paySubmit.textContent = "Save Payment";
    }
  });

  els.openAddCustomer.addEventListener("click", () => {
    els.addCustForm.reset();
    els.addCustModal.classList.remove("hidden");
  });
  els.addCustClose.addEventListener("click", () => els.addCustModal.classList.add("hidden"));
  els.addCustModal.addEventListener("click", (e) => {
    if (e.target === els.addCustModal) els.addCustModal.classList.add("hidden");
  });

  els.addCustForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    els.addCustSubmit.disabled = true;
    els.addCustSubmit.textContent = "Saving...";
    try {
      const res = await apiJson("/api/owner/customers", {
        method: "POST",
        body: JSON.stringify({
          name: els.addCustName.value,
          phone: els.addCustPhone.value,
          pin: els.addCustPin.value,
        }),
      });
      els.addCustModal.classList.add("hidden");
      showToast(`Customer added (PIN: ${res.assigned_pin})`, "success");
      await loadDashboard(false);
    } catch (err) {
      showToast(err.message || "Could not add customer", "error");
    } finally {
      els.addCustSubmit.disabled = false;
      els.addCustSubmit.textContent = "Save Customer";
    }
  });

  els.resetPinClose.addEventListener("click", () => els.resetPinModal.classList.add("hidden"));
  els.resetPinModal.addEventListener("click", (e) => {
    if (e.target === els.resetPinModal) els.resetPinModal.classList.add("hidden");
  });

  els.resetPinForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const custId = els.resetPinCustId.value;
    els.resetPinSubmit.disabled = true;
    els.resetPinSubmit.textContent = "Updating...";
    try {
      const res = await apiJson(`/api/owner/customers/${custId}/reset-pin`, {
        method: "POST",
        body: JSON.stringify({ pin: els.resetPinInput.value }),
      });
      els.resetPinModal.classList.add("hidden");
      showToast(res.message || "PIN updated!", "success");
    } catch (err) {
      showToast(err.message || "Could not update PIN", "error");
    } finally {
      els.resetPinSubmit.disabled = false;
      els.resetPinSubmit.textContent = "Update 4-Digit PIN";
    }
  });

  els.settingsForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    els.saveSettingsBtn.disabled = true;
    els.saveSettingsBtn.textContent = "Saving...";
    try {
      await apiJson("/api/owner/settings", {
        method: "PUT",
        body: JSON.stringify({
          business_name: els.setBusiness.value,
          phone: els.setPhone.value,
          upi_id: els.setUpi.value,
          owner_username: els.setUsername.value,
          new_owner_pin: els.setPin.value,
        }),
      });
      showToast("Settings saved!", "success");
      await loadDashboard(false);
    } catch (err) {
      showToast(err.message || "Could not save settings", "error");
    } finally {
      els.saveSettingsBtn.disabled = false;
      els.saveSettingsBtn.textContent = "Save Settings";
    }
  });

  document.addEventListener("visibilitychange", () => {
    if (state.authenticated && document.visibilityState === "visible") {
      loadDashboard(false);
    }
  });

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  bootstrap();
})();
