const $ = id => document.getElementById(id);
const state = { notices: [] };

function dateTime(value) {
  if (!value) return "Not available";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "Not available";
  return parsed.toLocaleString("en-IN", {
    day: "numeric", month: "short", year: "numeric",
    hour: "2-digit", minute: "2-digit"
  });
}

function dateOnly(value) {
  if (!value) return "Date not stated on source page";
  const parsed = new Date(value + "T00:00:00");
  if (Number.isNaN(parsed.getTime())) return "Date not stated on source page";
  return parsed.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

function safeOfficialUrl(value) {
  try {
    const url = new URL(value);
    if (url.protocol !== "https:") return "";
    const host = url.hostname.toLowerCase();
    const allowedHosts = [
      "ibps.in", "tnpsc.gov.in", "trb.tn.gov.in", "upsc.gov.in", "ssc.gov.in",
      "isro.gov.in", "indiapost.gov.in", "mha.gov.in", "rrbchennai.gov.in", "drdo.gov.in",
      "jagranjosh.com", "adda247.com", "sarkarijobs.com", "freejobalert.com",
      "sarkariresult.com", "jobrojgar.com", "rojgarwithankit.com",
      "tamilanjobs.com", "tamilanguide.in", "t.me"
    ];
    return allowedHosts.some(domain => host === domain || host.endsWith("." + domain)) ? url.href : "";
  } catch {
    return "";
  }
}

function safeExternalHttpsUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" ? url.href : "";
  } catch {
    return "";
  }
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderSourceStatus(data) {
  const panel = $("scan-status");
  const details = $("source-status");
  const status = data.scan_status || "unknown";
  const lastSuccess = data.last_successful_scan_at
    ? dateTime(data.last_successful_scan_at)
    : "No successful scan recorded yet";

  panel.hidden = false;
  panel.className = "scan-status " + status;

  if (status === "success") {
    panel.textContent = `Automatic scan completed. Last successful source check: ${lastSuccess}.`;
  } else if (status === "partial") {
    panel.textContent = `Some official and aggregator sources were unavailable. Successful sources were checked at ${lastSuccess}; see source availability details.`;
  } else if (status === "unavailable") {
    panel.textContent = `The latest automatic scan could not access any configured source. The previous notice feed has been retained. Last successful source check: ${lastSuccess}.`;
  } else {
    panel.textContent = "Source scan status is not available. Check the original recruitment websites directly.";
  }

  details.replaceChildren();
  for (const source of (Array.isArray(data.source_status) ? data.source_status : [])) {
    const row = element("div", "source-status-row");
    const heading = element("div", "source-status-heading");
    heading.append(element("b", "", source.name || source.id || "Recruitment source"));
    const statusGroup = element("div", "source-status-tags");
    statusGroup.append(element("span", "source-layer-badge", source.source_type === "aggregator" ? "Aggregator" : "Official"));
    statusGroup.append(element("span", "source-status-badge " + (source.status || "warning"), source.status === "ok" ? "Scanned" : "Unavailable"));
    heading.append(statusGroup);
    row.append(heading);
    row.append(element("p", "", source.note || (source.status === "ok" ? `${source.found || 0} links found` : "No source details supplied.")));
    details.append(row);
  }
}

function renderNotices() {
  const query = $("notice-search").value.trim().toLowerCase();
  const type = $("notice-type").value;
  const region = $("notice-region").value;
  const sourceType = $("notice-source-type").value;
  const sort = $("notice-sort").value;

  const items = state.notices.filter(item => {
    const haystack = [item.title, item.source_name, item.region, item.notice_type, item.source_context].join(" ").toLowerCase();
    return (!query || haystack.includes(query))
      && (!type || item.notice_type === type)
      && (!region || item.region === region)
      && (!sourceType || (item.source_type || "official") === sourceType);
  });

  items.sort((a, b) => {
    if (sort === "title") return (a.title || "").localeCompare(b.title || "");
    const dateA = a.notice_date || a.detected_at || "";
    const dateB = b.notice_date || b.detected_at || "";
    const comparison = dateA.localeCompare(dateB);
    return sort === "oldest" ? comparison : -comparison;
  });

  $("notice-count").textContent = `Showing ${items.length} of ${state.notices.length} detected notices`;
  $("notice-list").replaceChildren();
  $("notice-empty").hidden = items.length > 0;

  for (const item of items) {
    const card = element("article", "notice-card");
    const top = element("div", "notice-card-top");
    top.append(element("span", "notice-type", item.notice_type || "Official notice"));
    top.append(element("span", "notice-region", item.region || "India"));
    card.append(top);
    card.append(element("h2", "", item.title || "Untitled official notice"));
    card.append(element("p", "notice-source", item.source_name || "Official source"));
    if (item.source_context && item.source_context !== item.title) {
      card.append(element("p", "notice-context", item.source_context));
    }
    const bottom = element("div", "notice-card-bottom");
    const dateLabel = item.notice_date
      ? `Notice dated ${dateOnly(item.notice_date)} · Detected ${dateTime(item.detected_at)}`
      : `Detected ${dateTime(item.detected_at)} · Source date not extracted`;
    bottom.append(element("span", "", dateLabel));
    const sourceDates = [];
    if (item.source_opening_date) sourceDates.push(`Source opening date: ${dateOnly(item.source_opening_date)}`);
    if (item.source_last_date) sourceDates.push(`Source last date: ${dateOnly(item.source_last_date)}`);
    if (sourceDates.length) {
      card.append(element("p", "notice-context", sourceDates.join(" · ") + " (as displayed by the source page; verify in the original notice)"));
    }
    if (item.aggregator_vacancy_count || item.aggregator_qualification) {
      const details = [];
      if (item.aggregator_vacancy_count) details.push("Aggregator-listed vacancies: " + item.aggregator_vacancy_count);
      if (item.aggregator_qualification) details.push("Aggregator-listed qualification: " + item.aggregator_qualification);
      card.append(element("p", "notice-context", details.join(" · ") + " (unverified)"));
    }
    if (item.article_published_at) {
      card.append(element("p", "notice-context", "Aggregator article date: " + item.article_published_at));
    }
    const candidateLinks = Array.isArray(item.candidate_issuing_links) ? item.candidate_issuing_links : [];
    if (candidateLinks.length) {
      const section = element("div", "candidate-link-section");
      section.append(element("p", "candidate-link-heading", "Possible issuing-organisation links · verify before use"));
      for (const candidate of candidateLinks.slice(0, 4)) {
        const candidateLink = element("a", "candidate-link", candidate.label || candidate.host || "Open linked source");
        candidateLink.href = safeExternalHttpsUrl(candidate.url);
        candidateLink.target = "_blank";
        candidateLink.rel = "noopener noreferrer";
        if (candidateLink.href) section.append(candidateLink);
      }
      card.append(section);
    }
    const isAggregator = item.source_type === "aggregator";
    if (isAggregator) {
      card.append(element("p", "notice-source-warning", "Aggregator discovery · not independently verified"));
    }
    const link = element("a", "notice-open", isAggregator ? "Read aggregator summary ↗" : "Open issuing-organisation page ↗");
    link.href = safeOfficialUrl(isAggregator ? item.source_article_url : item.official_url);
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    if (link.href) bottom.append(link);
    card.append(bottom);
    $("notice-list").append(card);
  }
}

async function loadNotices() {
  $("year").textContent = new Date().getFullYear();
  const navButton = document.querySelector(".menu-toggle");
  navButton.addEventListener("click", event => {
    const nav = document.querySelector(".main-nav");
    const open = nav.classList.toggle("open");
    event.currentTarget.setAttribute("aria-expanded", String(open));
  });

  try {
    const response = await fetch("/data/discovered-notices.json", { cache: "no-store" });
    if (!response.ok) throw new Error(`Feed request failed with HTTP ${response.status}`);
    const data = await response.json();
    state.notices = Array.isArray(data.notices) ? data.notices : [];
    $("notice-loading").hidden = true;
    if (data.generated_at) {
      $("notice-updated").textContent = `Feed last changed ${dateTime(data.generated_at)}`;
    }
    renderSourceStatus(data);
    renderNotices();
  } catch (error) {
    console.error("Unable to load notice feed:", error);
    $("notice-loading").hidden = true;
    $("notice-error").hidden = false;
  }
}

["notice-search", "notice-type", "notice-region", "notice-source-type", "notice-sort"].forEach(id => {
  $(id).addEventListener(id === "notice-search" ? "input" : "change", renderNotices);
});

loadNotices();
