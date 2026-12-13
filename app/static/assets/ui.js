"use strict";

const TOKEN_KEY = "url-shortener-token";
const EMAIL_KEY = "shortify-email";
const RETURN_PATH_KEY = "url-shortener-return-path";
const PENDING_URL_KEY = "shortify-pending-url";
const NOTICE_KEY = "url-shortener-notice";
const THEME_KEY = "shortify-theme";
const PAGE = document.body.dataset.page;
const SHORT_CODE_PATTERN = /^[A-Za-z0-9]{7}$/;
const activeCharts = new WeakMap();
const qrObjectUrls = [];

class ApiError extends Error {
  constructor(status, detail, retryAfter) {
    super(`Request failed (${status}).`);
    this.status = status;
    this.detail = detail;
    this.retryAfter = retryAfter;
  }
}

function isUiReturnPath(path) {
  return /^\/dashboard(?:\/links(?:\/[A-Za-z0-9]{7})?|\/analytics)?$/.test(path);
}

function rememberCurrentUiPath() {
  const path = window.location.pathname;
  if (isUiReturnPath(path)) {
    sessionStorage.setItem(RETURN_PATH_KEY, path);
  }
}

function returnPathAfterLogin() {
  const path = sessionStorage.getItem(RETURN_PATH_KEY) || "";
  sessionStorage.removeItem(RETURN_PATH_KEY);
  return isUiReturnPath(path) ? path : "/dashboard";
}

function setMessage(selector, message) {
  const target = document.querySelector(selector);
  if (target) {
    target.textContent = message;
  }
}

function consumePageNotice() {
  setMessage("#page-notice", sessionStorage.getItem(NOTICE_KEY) || "");
  sessionStorage.removeItem(NOTICE_KEY);
}

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem(THEME_KEY, theme);
  const button = document.querySelector("#theme-toggle");
  if (button) {
    const nextTheme = theme === "dark" ? "light" : "dark";
    button.setAttribute("aria-label", `Switch to ${nextTheme} theme`);
    button.setAttribute("aria-pressed", String(theme === "dark"));
    const label = button.querySelector("#theme-label");
    if (label) {
      label.textContent = `${theme === "dark" ? "Dark" : "Light"} theme`;
    }
  }
}

function initializeTheme() {
  const savedTheme = localStorage.getItem(THEME_KEY);
  const initialTheme = savedTheme === "light" || savedTheme === "dark"
    ? savedTheme
    : (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  document.documentElement.dataset.theme = initialTheme;
  const button = document.querySelector("#theme-toggle");
  if (button) {
    button.addEventListener("click", () => {
      const currentTheme = document.documentElement.dataset.theme;
      setTheme(currentTheme === "dark" ? "light" : "dark");
    });
    const nextTheme = initialTheme === "dark" ? "light" : "dark";
    button.setAttribute("aria-label", `Switch to ${nextTheme} theme`);
    button.setAttribute("aria-pressed", String(initialTheme === "dark"));
  }
  const label = document.querySelector("#theme-label");
  if (label) {
    label.textContent = `${initialTheme === "dark" ? "Dark" : "Light"} theme`;
  }
}

function expireSession() {
  rememberCurrentUiPath();
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(EMAIL_KEY);
  sessionStorage.setItem(NOTICE_KEY, "Your session expired. Please sign in again.");
  window.location.replace("/login");
}

function describeError(error) {
  if (error.status === 401) {
    return "Email or password is incorrect.";
  }
  if (error.status === 404) {
    return "This link was not found or is no longer available.";
  }
  if (error.status === 429) {
    const retrySeconds = Number.parseInt(error.retryAfter || "", 10);
    return Number.isFinite(retrySeconds)
      ? `Too many requests. Try again in ${retrySeconds} seconds.`
      : "Too many requests. Please wait before trying again.";
  }
  if (error.status === 422 && Array.isArray(error.detail)) {
    return error.detail.map((item) => item.msg || "Invalid input.").join(" ");
  }
  if (typeof error.detail === "string" && error.detail) {
    return error.detail;
  }
  return error.status
    ? `Request failed (${error.status}). Please try again.`
    : error.message;
}

async function apiRequest(path, options = {}) {
  const authenticated = options.auth !== false;
  const headers = { Accept: "application/json" };
  if (authenticated) {
    const token = sessionStorage.getItem(TOKEN_KEY);
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  }
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  const response = await fetch(path, {
    method: options.method || "GET",
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });

  if (response.status === 401 && authenticated) {
    expireSession();
    throw new ApiError(401, null, null);
  }
  if (!response.ok) {
    let detail = null;
    try {
      detail = (await response.json()).detail;
    } catch {
      detail = null;
    }
    throw new ApiError(response.status, detail, response.headers.get("Retry-After"));
  }
  if (response.status === 204) {
    return null;
  }
  if (options.responseType === "blob") {
    return response.blob();
  }
  return response.json();
}

function initializePage() {
  initializeTheme();
  const email = sessionStorage.getItem(EMAIL_KEY);
  const emailTarget = document.querySelector("#user-email");
  if (emailTarget) {
    emailTarget.textContent = email || "";
  }

  if (PAGE === "logout") {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(EMAIL_KEY);
    sessionStorage.removeItem(RETURN_PATH_KEY);
    sessionStorage.removeItem(PENDING_URL_KEY);
    sessionStorage.setItem(NOTICE_KEY, "You have been logged out.");
    window.location.replace("/login");
    return false;
  }

  const hasToken = Boolean(sessionStorage.getItem(TOKEN_KEY));
  const protectedPages = new Set(["dashboard", "history", "analytics", "detail"]);
  if (protectedPages.has(PAGE) && !hasToken) {
    rememberCurrentUiPath();
    sessionStorage.setItem(NOTICE_KEY, "Sign in to view your links.");
    window.location.replace("/login");
    return false;
  }
  if ((PAGE === "login" || PAGE === "signup") && hasToken) {
    window.location.replace("/dashboard");
    return false;
  }
  consumePageNotice();
  return true;
}

function makeElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) {
    element.className = className;
  }
  if (text !== undefined) {
    element.textContent = text;
  }
  return element;
}

function safeHttpUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:" ? url.href : null;
  } catch {
    return null;
  }
}

function shortUrlFor(code) {
  if (!SHORT_CODE_PATTERN.test(code)) {
    throw new Error("The API returned an invalid short code.");
  }
  return new URL(`/${encodeURIComponent(code)}`, window.location.origin).href;
}

function formatNumber(value) {
  return Number(value).toLocaleString();
}

function formatDate(value) {
  const timestamp = Date.parse(value);
  return Number.isFinite(timestamp)
    ? new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(timestamp)
    : "Date unavailable";
}

function linkStatus(link) {
  if (link.expires_at && Date.parse(link.expires_at) <= Date.now()) {
    return { label: "Expired", className: "status-pill expired" };
  }
  if (!link.is_active) {
    return { label: "Inactive", className: "status-pill inactive" };
  }
  return { label: "Active", className: "status-pill" };
}

async function mapWithLimit(items, limit, mapper) {
  const results = new Array(items.length);
  let nextIndex = 0;
  const workers = Array.from(
    { length: Math.min(limit, items.length) },
    async () => {
      while (nextIndex < items.length) {
        const index = nextIndex;
        nextIndex += 1;
        results[index] = await mapper(items[index], index);
      }
    },
  );
  await Promise.all(workers);
  return results;
}

async function linkStats(link) {
  return apiRequest(`/links/${encodeURIComponent(link.short_code)}/stats`);
}

async function linkQr(link) {
  const blob = await apiRequest(
    `/links/${encodeURIComponent(link.short_code)}/qr`,
    { responseType: "blob" },
  );
  const url = URL.createObjectURL(blob);
  qrObjectUrls.push(url);
  return url;
}

function createClickChart(canvas, series, label) {
  if (!window.Chart) {
    return false;
  }
  const previous = activeCharts.get(canvas);
  if (previous) {
    previous.destroy();
  }
  const chart = new window.Chart(canvas, {
    type: "line",
    data: {
      labels: series.map((entry) => entry.date),
      datasets: [{
        label,
        data: series.map((entry) => entry.count),
        borderColor: "#4b82ff",
        backgroundColor: "rgba(75, 130, 255, 0.14)",
        fill: true,
        tension: 0.28,
        pointRadius: 2,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        y: { beginAtZero: true, ticks: { precision: 0 } },
        x: { grid: { display: false } },
      },
      plugins: { legend: { display: false } },
    },
  });
  activeCharts.set(canvas, chart);
  return true;
}

function renderReferrers(referrers, listSelector, emptySelector) {
  const list = document.querySelector(listSelector);
  const empty = document.querySelector(emptySelector);
  list.replaceChildren();
  empty.hidden = referrers.length !== 0;
  for (const referrer of referrers) {
    const item = makeElement("li");
    item.append(
      makeElement("strong", "", referrer.host),
      makeElement("span", "referrer-count", ` · ${formatNumber(referrer.count)} clicks`),
    );
    list.append(item);
  }
}

function aggregateStats(stats) {
  const dailyCounts = new Map();
  const referrerCounts = new Map();
  for (const item of stats) {
    for (const day of item.clicks_per_day) {
      dailyCounts.set(day.date, (dailyCounts.get(day.date) || 0) + day.count);
    }
    for (const referrer of item.top_referrers) {
      referrerCounts.set(
        referrer.host,
        (referrerCounts.get(referrer.host) || 0) + referrer.count,
      );
    }
  }
  return {
    clicksPerDay: [...dailyCounts]
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([date, count]) => ({ date, count })),
    referrers: [...referrerCounts]
      .sort(([hostA, countA], [hostB, countB]) => countB - countA || hostA.localeCompare(hostB))
      .slice(0, 10)
      .map(([host, count]) => ({ host, count })),
  };
}

function showShortUrl(shortUrl, resultSelector, linkSelector, copySelector) {
  const result = document.querySelector(resultSelector);
  const link = document.querySelector(linkSelector);
  link.textContent = shortUrl;
  link.href = shortUrl;
  result.hidden = false;
  setMessage("#copy-message", "");
  const copyButton = document.querySelector(copySelector);
  copyButton.onclick = async () => {
    try {
      await copyText(shortUrl);
      setMessage("#copy-message", "Short link copied.");
    } catch (error) {
      setMessage("#copy-message", error.message);
    }
  };
}

async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const field = makeElement("textarea");
  field.value = text;
  field.setAttribute("readonly", "");
  field.setAttribute("aria-hidden", "true");
  document.body.append(field);
  field.select();
  const copied = document.execCommand("copy");
  field.remove();
  if (!copied) {
    throw new Error("Copy is not available in this browser.");
  }
}

async function handleShorten(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const input = document.querySelector("#shorten-url");
  if (!form.reportValidity()) {
    return;
  }
  const originalUrl = input.value.trim();
  const button = form.querySelector("button[type='submit']");
  setMessage("#shorten-message", "");
  button.disabled = true;
  try {
    if (PAGE === "landing") {
      sessionStorage.setItem(PENDING_URL_KEY, originalUrl);
      sessionStorage.setItem(RETURN_PATH_KEY, "/dashboard");
      if (sessionStorage.getItem(TOKEN_KEY)) {
        window.location.assign("/dashboard");
      } else {
        sessionStorage.setItem(NOTICE_KEY, "Create an account or sign in to shorten this URL.");
        window.location.assign("/signup");
      }
      return;
    }
    const created = await apiRequest("/links", {
      method: "POST",
      body: { original_url: originalUrl },
    });
    const shortUrl = shortUrlFor(created.short_code);
    showShortUrl(shortUrl, "#short-url-result", "#short-url-link", "#copy-short-url");
    input.value = "";
    if (PAGE === "dashboard") {
      await loadDashboard();
    } else if (PAGE === "history") {
      await loadHistory();
    }
  } catch (error) {
    setMessage("#shorten-message", describeError(error));
  } finally {
    button.disabled = false;
  }
}

async function refreshClipboardInput() {
  const toggle = document.querySelector("#clipboard-toggle");
  if (!toggle || !toggle.checked) {
    return;
  }
  if (!navigator.clipboard || typeof navigator.clipboard.readText !== "function") {
    toggle.checked = false;
    setMessage("#shorten-message", "Clipboard access is unavailable in this browser.");
    return;
  }
  try {
    const clipboardText = await navigator.clipboard.readText();
    if (clipboardText) {
      document.querySelector("#shorten-url").value = clipboardText;
      setMessage("#shorten-message", "URL pasted from clipboard.");
    }
  } catch {
    toggle.checked = false;
    setMessage("#shorten-message", "Clipboard permission was not granted.");
  }
}

function initializeClipboardToggle() {
  const toggle = document.querySelector("#clipboard-toggle");
  if (!toggle) {
    return;
  }
  toggle.checked = false;
  toggle.addEventListener("change", refreshClipboardInput);
  window.addEventListener("focus", refreshClipboardInput);
}

function renderNewestLinks(bundles) {
  const list = document.querySelector("#newest-links");
  list.replaceChildren();
  for (const bundle of bundles) {
    const item = makeElement("article", "newest-item");
    const shortLink = makeElement("a", "breakable", shortUrlFor(bundle.link.short_code));
    shortLink.href = shortUrlFor(bundle.link.short_code);
    const clicks = makeElement("span", "", `${formatNumber(bundle.stats.total_clicks)} clicks`);
    const copy = makeElement("button", "copy-button", "Copy");
    copy.type = "button";
    copy.addEventListener("click", async () => {
      try {
        await copyText(shortLink.href);
        setMessage("#page-notice", "Short link copied.");
      } catch (error) {
        setMessage("#page-notice", error.message);
      }
    });
    const destination = makeElement("span", "newest-destination", bundle.link.original_url);
    item.append(shortLink, clicks, copy, destination);
    list.append(item);
  }
}

async function loadDashboard() {
  const loading = document.querySelector("#newest-loading");
  const empty = document.querySelector("#newest-empty");
  const errorTarget = document.querySelector("#newest-error");
  const pendingUrl = sessionStorage.getItem(PENDING_URL_KEY);
  if (pendingUrl) {
    document.querySelector("#shorten-url").value = pendingUrl;
    sessionStorage.removeItem(PENDING_URL_KEY);
  }
  try {
    const links = await apiRequest("/links");
    empty.hidden = links.length !== 0;
    const newest = links.slice(0, 5);
    const bundles = await mapWithLimit(newest, 4, async (link) => ({
      link,
      stats: await linkStats(link),
    }));
    renderNewestLinks(bundles);
  } catch (error) {
    if (error.status !== 401) {
      errorTarget.textContent = describeError(error);
    }
  } finally {
    loading.hidden = true;
  }
}

function makeNeutralLinkIcon() {
  return makeElement("span", "neutral-link-icon", "↗");
}

function makeDestination(link) {
  const anchor = makeElement("a", "original-link");
  const icon = makeNeutralLinkIcon();
  const text = makeElement("span", "", link.original_url);
  anchor.append(icon, text);
  const safeUrl = safeHttpUrl(link.original_url);
  if (safeUrl) {
    anchor.href = safeUrl;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
  }
  anchor.title = link.original_url;
  return anchor;
}

function makeQrImage(objectUrl, code) {
  const image = makeElement("img", "qr-thumbnail");
  image.src = objectUrl;
  image.alt = `QR code for ${code}`;
  return image;
}

function makeDeleteControl(code, onDelete) {
  const wrapper = makeElement("div", "delete-control");
  const deleteButton = makeElement("button", "delete-button", "Delete");
  deleteButton.type = "button";
  const confirmation = makeElement("div", "confirmation");
  confirmation.hidden = true;
  confirmation.setAttribute("role", "group");
  confirmation.setAttribute("aria-label", `Confirm delete for ${code}`);
  confirmation.append(makeElement("p", "", "Deactivate this link?"));
  const confirmButton = makeElement("button", "delete-button", "Confirm");
  confirmButton.type = "button";
  const cancelButton = makeElement("button", "secondary-button", "Cancel");
  cancelButton.type = "button";
  deleteButton.addEventListener("click", () => {
    confirmation.hidden = false;
    confirmButton.focus();
  });
  cancelButton.addEventListener("click", () => {
    confirmation.hidden = true;
    deleteButton.focus();
  });
  confirmButton.addEventListener("click", async () => {
    confirmButton.disabled = true;
    try {
      await apiRequest(`/links/${encodeURIComponent(code)}`, { method: "DELETE" });
      await onDelete();
    } catch (error) {
      confirmation.append(makeElement("p", "form-message", describeError(error)));
      confirmButton.disabled = false;
    }
  });
  const actions = makeElement("div", "button-row");
  actions.append(confirmButton, cancelButton);
  confirmation.append(actions);
  wrapper.append(deleteButton, confirmation);
  return wrapper;
}

function makeHistoryDesktopRow(bundle) {
  const { link, stats, qrUrl } = bundle;
  const row = document.createElement("tr");
  row.dataset.search = `${link.short_code} ${link.original_url}`.toLowerCase();
  const shortCell = document.createElement("td");
  shortCell.className = "short-link-cell";
  const shortUrl = shortUrlFor(link.short_code);
  const shortAnchor = makeElement("a", "", shortUrl);
  shortAnchor.href = shortUrl;
  shortAnchor.target = "_blank";
  shortAnchor.rel = "noopener noreferrer";
  const copy = makeElement("button", "copy-button", "Copy");
  copy.type = "button";
  copy.setAttribute("aria-label", `Copy short link ${link.short_code}`);
  copy.addEventListener("click", () => copyHistoryUrl(shortUrl));
  shortCell.append(shortAnchor, copy);

  const originalCell = document.createElement("td");
  originalCell.append(makeDestination(link));
  const qrCell = document.createElement("td");
  qrCell.append(makeQrImage(qrUrl, link.short_code));
  const clicksCell = makeElement("td", "", formatNumber(stats.total_clicks));
  const statusCell = document.createElement("td");
  const status = linkStatus(link);
  statusCell.append(makeElement("span", status.className, status.label));
  const dateCell = makeElement("td", "", formatDate(link.created_at));
  const actionCell = document.createElement("td");
  const detailsLink = makeElement("a", "", "Details");
  detailsLink.href = `/dashboard/links/${encodeURIComponent(link.short_code)}`;
  actionCell.append(detailsLink);
  actionCell.append(makeDeleteControl(link.short_code, reloadHistoryAfterDelete));
  row.append(shortCell, originalCell, qrCell, clicksCell, statusCell, dateCell, actionCell);
  return row;
}

function makeHistoryMobileRow(bundle) {
  const { link, stats, qrUrl } = bundle;
  const details = document.createElement("details");
  details.dataset.search = `${link.short_code} ${link.original_url}`.toLowerCase();
  const summary = document.createElement("summary");
  const shortUrl = shortUrlFor(link.short_code);
  const shortLabel = makeElement("span", "mobile-summary-link", shortUrl);
  const status = linkStatus(link);
  const statusLabel = makeElement("span", status.className, status.label);
  summary.append(shortLabel, statusLabel);
  const content = makeElement("div", "mobile-history-detail");
  const top = makeElement("div", "mobile-history-meta", `${formatNumber(stats.total_clicks)} clicks · ${formatDate(link.created_at)}`);
  const detailLink = makeElement("a", "", "View link details");
  detailLink.href = `/dashboard/links/${encodeURIComponent(link.short_code)}`;
  content.append(top, detailLink, makeDestination(link), makeQrImage(qrUrl, link.short_code));
  const copy = makeElement("button", "copy-button", "Copy short link");
  copy.type = "button";
  copy.setAttribute("aria-label", `Copy short link ${link.short_code}`);
  copy.addEventListener("click", () => copyHistoryUrl(shortUrl));
  content.append(copy, makeDeleteControl(link.short_code, reloadHistoryAfterDelete));
  details.append(summary, content);
  return details;
}

function filterHistoryRows() {
  const query = document.querySelector("#history-search").value.trim().toLowerCase();
  const desktopRows = [...document.querySelectorAll("#history-body tr")];
  const mobileRows = [...document.querySelectorAll("#history-mobile details")];
  for (const row of desktopRows) {
    row.hidden = query !== "" && !row.dataset.search.includes(query);
  }
  for (const row of mobileRows) {
    row.hidden = query !== "" && !row.dataset.search.includes(query);
  }
  document.querySelector("#history-no-results").hidden =
    query === "" || desktopRows.some((row) => !row.hidden);
}

async function copyHistoryUrl(url) {
  try {
    await copyText(url);
    setMessage("#page-notice", "Short link copied.");
  } catch (error) {
    setMessage("#page-notice", error.message);
  }
}

async function reloadHistoryAfterDelete() {
  setMessage("#page-notice", "Link deleted.");
  await loadHistory();
}

async function loadHistory() {
  const loading = document.querySelector("#history-loading");
  const empty = document.querySelector("#history-empty");
  const errorTarget = document.querySelector("#history-error");
  const tableWrap = document.querySelector("#history-table-wrap");
  const tableBody = document.querySelector("#history-body");
  const mobile = document.querySelector("#history-mobile");
  const searchWrap = document.querySelector("#history-search-wrap");
  tableBody.replaceChildren();
  mobile.replaceChildren();
  try {
    const links = await apiRequest("/links");
    document.querySelector("#history-count").textContent = `(${links.length})`;
    empty.hidden = links.length !== 0;
    tableWrap.hidden = links.length === 0;
    mobile.hidden = links.length === 0;
    searchWrap.hidden = links.length === 0;
    if (!links.length) {
      document.querySelector("#history-no-results").hidden = true;
      return;
    }
    const bundles = await mapWithLimit(links, 4, async (link) => {
      const [stats, qrUrl] = await Promise.all([linkStats(link), linkQr(link)]);
      return { link, stats, qrUrl };
    });
    for (const bundle of bundles) {
      tableBody.append(makeHistoryDesktopRow(bundle));
      mobile.append(makeHistoryMobileRow(bundle));
    }
    filterHistoryRows();
  } catch (error) {
    tableWrap.hidden = true;
    mobile.hidden = true;
    searchWrap.hidden = true;
    if (error.status !== 401) {
      errorTarget.textContent = describeError(error);
    }
  } finally {
    loading.hidden = true;
  }
}

async function loadAnalytics() {
  const loading = document.querySelector("#analytics-loading");
  const empty = document.querySelector("#analytics-empty");
  const content = document.querySelector("#analytics-content");
  const errorTarget = document.querySelector("#analytics-error");
  try {
    const links = await apiRequest("/links");
    if (!links.length) {
      empty.hidden = false;
      loading.hidden = true;
      return;
    }
    const stats = await mapWithLimit(links, 4, linkStats);
    const aggregate = aggregateStats(stats);
    const chartReady = createClickChart(
      document.querySelector("#analytics-chart"),
      aggregate.clicksPerDay,
      "Clicks",
    );
    renderReferrers(
      aggregate.referrers,
      "#analytics-referrer-list",
      "#analytics-referrers-empty",
    );
    content.hidden = false;
    if (!chartReady) {
      errorTarget.textContent = "The chart library could not be loaded.";
    }
  } catch (error) {
    if (error.status !== 401) {
      errorTarget.textContent = describeError(error);
    }
  } finally {
    loading.hidden = true;
  }
}

function addDetailDelete(code) {
  const area = document.querySelector("#detail-delete");
  const controls = makeDeleteControl(code, async () => {
    sessionStorage.setItem(NOTICE_KEY, "Link deleted.");
    window.location.assign("/dashboard/links");
  });
  area.append(controls);
}

async function loadLinkDetail() {
  const loading = document.querySelector("#detail-loading");
  const errorTarget = document.querySelector("#detail-error");
  const content = document.querySelector("#detail-content");
  const code = window.location.pathname.split("/").pop();
  if (!SHORT_CODE_PATTERN.test(code)) {
    loading.hidden = true;
    errorTarget.textContent = "This link was not found (404).";
    return;
  }
  try {
    const links = await apiRequest("/links");
    const link = links.find((item) => item.short_code === code);
    if (!link) {
      throw new ApiError(404, "Link not found.", null);
    }
    const [stats, qrUrl] = await Promise.all([linkStats(link), linkQr(link)]);
    document.querySelector("#short-code-heading").textContent = code;
    const original = document.querySelector("#original-url");
    original.textContent = link.original_url;
    const safeDestination = safeHttpUrl(link.original_url);
    if (safeDestination) {
      original.href = safeDestination;
    } else {
      original.removeAttribute("href");
    }
    document.querySelector("#total-clicks").textContent = formatNumber(stats.total_clicks);
    renderReferrers(stats.top_referrers, "#referrer-list", "#referrers-empty");
    if (!createClickChart(
      document.querySelector("#click-chart"),
      stats.clicks_per_day,
      "Clicks",
    )) {
      errorTarget.textContent = "The chart library could not be loaded.";
    }
    const qrImage = document.querySelector("#qr-image");
    qrImage.src = qrUrl;
    qrImage.hidden = false;
    content.hidden = false;
    document.querySelector("#qr-loading").hidden = true;
    document.querySelector("#copy-url").addEventListener("click", async () => {
      try {
        await copyText(shortUrlFor(code));
        setMessage("#copy-message", "Short link copied.");
      } catch (error) {
        setMessage("#copy-message", error.message);
      }
    });
    addDetailDelete(code);
  } catch (error) {
    document.querySelector("#qr-loading").hidden = true;
    if (error.status !== 401) {
      errorTarget.textContent = describeError(error);
    }
  } finally {
    loading.hidden = true;
  }
}

async function handleLogin(event) {
  event.preventDefault();
  const form = event.currentTarget;
  if (!form.reportValidity()) {
    return;
  }
  setMessage("#form-message", "");
  const email = document.querySelector("#login-email").value.trim();
  const password = document.querySelector("#login-password").value;
  const button = form.querySelector("button[type='submit']");
  button.disabled = true;
  try {
    const result = await apiRequest("/auth/login", {
      method: "POST",
      auth: false,
      body: { email, password },
    });
    sessionStorage.setItem(TOKEN_KEY, result.access_token);
    sessionStorage.setItem(EMAIL_KEY, email.toLowerCase());
    document.querySelector("#login-password").value = "";
    window.location.assign(returnPathAfterLogin());
  } catch (error) {
    setMessage("#form-message", describeError(error));
  } finally {
    button.disabled = false;
  }
}

async function handleSignup(event) {
  event.preventDefault();
  const form = event.currentTarget;
  if (!form.reportValidity()) {
    return;
  }
  setMessage("#form-message", "");
  const email = document.querySelector("#signup-email").value.trim();
  const password = document.querySelector("#signup-password").value;
  const button = form.querySelector("button[type='submit']");
  button.disabled = true;
  try {
    await apiRequest("/auth/signup", {
      method: "POST",
      auth: false,
      body: { email, password },
    });
    sessionStorage.setItem(NOTICE_KEY, "Account created. Sign in to continue.");
    window.location.assign("/login");
  } catch (error) {
    setMessage("#form-message", describeError(error));
  } finally {
    button.disabled = false;
  }
}

window.addEventListener("pagehide", () => {
  for (const url of qrObjectUrls) {
    URL.revokeObjectURL(url);
  }
});

if (initializePage()) {
  if (PAGE === "landing" || PAGE === "dashboard" || PAGE === "history") {
    document.querySelector("#shorten-form").addEventListener("submit", handleShorten);
  }
  if (PAGE === "landing") {
    const token = sessionStorage.getItem(TOKEN_KEY);
    if (token) {
      document.querySelector("#landing-guest-actions").hidden = true;
      document.querySelector("#landing-user-actions").hidden = false;
      document.querySelector(".landing-note").textContent =
        "Your account is ready. Shorten a URL to continue in your dashboard.";
    }
  } else if (PAGE === "login") {
    document.querySelector("#login-form").addEventListener("submit", handleLogin);
  } else if (PAGE === "signup") {
    document.querySelector("#signup-form").addEventListener("submit", handleSignup);
  } else if (PAGE === "dashboard") {
    initializeClipboardToggle();
    loadDashboard();
  } else if (PAGE === "history") {
    document.querySelector("#history-search").addEventListener("input", filterHistoryRows);
    loadHistory();
  } else if (PAGE === "analytics") {
    loadAnalytics();
  } else if (PAGE === "detail") {
    loadLinkDetail();
  }
}
