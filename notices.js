const $ = id => document.getElementById(id);
const state = { notices: [] };

function dateTime(value) {
  if (!value) return "Not available";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "Not available";
  return parsed.toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric", month: "short", year: "numeric",
    hour: "2-digit", minute: "2-digit"
  });
}

function dateOnly(value) {
  if (!value) return "Date not stated on source page";
  const parsed = new Date(value + "T00:00:00+05:30");
  if (Number.isNaN(parsed.getTime())) return "Date not stated on source page";
  return parsed.toLocaleDateString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric", month: "short", year: "numeric"
  });
}

function isArchived(item) {
  if (item.discovery_status) return item.discovery_status === "archive";
  if (item.source_type !== "aggregator") return false;
  const currentYear = Number(new Intl.DateTimeFormat("en", { timeZone: "Asia/Kolkata", year: "numeric" }).format(new Date()));
  const years = (item.title || "").match(/\b20\d{2}\b/g) || [];
  if (years.some(year => Number(year) < currentYear)) return true;
  const todayInIndia = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
  if (item.source_last_date && item.source_last_date < todayInIndia) return true;
  return false;
}

function safeOfficialUrl(value) {
  try {
    const url = new URL(value);
    if (url.protocol !== "https:") return "";
    const host = url.hostname.toLowerCase();
    const institutionalHost = [".gov.in", ".nic.in", ".ac.in", ".edu.in"].some(suffix => host.endsWith(suffix));
    const trustedExactHosts = [
      "annauniv.edu", "nitt.edu", "cecri.res.in", "clri.org", "tncoopsrb.in",
      "tnpl.com", "hindustanpetroleum.com", "ntpc.co.in", "bhel.in",
      "ibps.in", "sbi.co.in", "sbi.bank.in", "tnpdcl.org", "orientalinsurance.org.in",
      "licindia.in", "bharatpetroleum.com", "iocl.com", "ongcindia.com",
      "gailonline.com", "bel-india.in", "hal-india.co.in", "cochinshipyard.in",
      "nmdc.co.in", "ecil.co.in", "nlcindia.in", "chennaimetrorail.org",
      "indianbank.bank.in", "canarabank.bank.in", "unionbankofindia.bank.in",
      "rbi.org.in", "opportunities.rbi.org.in", "bankofbaroda.bank.in", "uco.bank.in"
    ];
    const discoveryHosts = [
      "jagranjosh.com", "adda247.com", "sarkarijobs.com", "freejobalert.com",
      "sarkariresult.com", "jobrojgar.com", "rojgarwithankit.com",
      "tamilanjobs.com", "tamilanguide.in", "t.me"
    ];
    const matches = domains => domains.some(domain => host === domain || host.endsWith("." + domain));
    return institutionalHost || matches(trustedExactHosts) || matches(discoveryHosts) ? url.href : "";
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

function renderNotices() {
  const query = $("notice-search").value.trim().toLowerCase();
  const type = $("notice-type").value;
  const region = $("notice-region").value;
  const sourceType = $("notice-source-type").value;
  const age = $("notice-age").value;
  const sort = $("notice-sort").value;

  const items = state.notices.filter(item => {
    const haystack = [item.title, item.source_name, item.region, item.notice_type, item.source_context].join(" ").toLowerCase();
    return (!query || haystack.includes(query))
      && (!type || item.notice_type === type)
      && (!region || (item.region || "Not specified") === region)
      && (!sourceType || (item.source_type || "official") === sourceType)
      && (!age || (age === "archive" ? isArchived(item) : !isArchived(item)));
  });

  items.sort((a, b) => {
    if (sort === "title") return (a.title || "").localeCompare(b.title || "");
    const dateA = a.detected_at || "";
    const dateB = b.detected_at || "";
    const comparison = dateA.localeCompare(dateB);
    return sort === "oldest" ? comparison : -comparison;
  });

  $("notice-count").textContent = `Showing ${items.length} of ${state.notices.length} updates`;
  $("notice-list").replaceChildren();
  $("notice-empty").hidden = items.length > 0;

  for (const item of items) {
    const isAggregator = item.source_type === "aggregator";
    const card = element("article", "notice-card");
    const top = element("div", "notice-card-top");
    top.append(element("span", "notice-type", item.notice_type || "Notice"));
    const topMeta = element("span", "notice-card-meta");
    topMeta.append(element("span", "notice-region", item.region || "Not specified"));
    if (isArchived(item)) topMeta.append(element("span", "notice-archive-tag", "Archive"));
    top.append(topMeta);
    card.append(top);

    card.append(element("h2", "", item.title || "Untitled notice"));
    card.append(element(
      "p",
      "notice-source",
      `${item.source_name || "Source not specified"}${isAggregator ? " · Third-party listing" : " · Official source"}${item.listing_count > 1 ? ` · ${item.listing_count} related listings` : ""}`
    ));

    const details = [];
    if (isAggregator) {
      if (Array.isArray(item.reported_vacancy_counts) && item.reported_vacancy_counts.length > 1) {
        details.push(`Vacancies reported: ${item.reported_vacancy_counts.join(" / ")}`);
      } else if (item.aggregator_vacancy_count) {
        details.push(`${item.aggregator_vacancy_count} vacancies`);
      }
      if (Array.isArray(item.reported_qualifications) && item.reported_qualifications.length > 1) {
        details.push("Qualifications vary by listing");
      } else if (item.aggregator_qualification) {
        const qualification = String(item.aggregator_qualification).replace(/[,;|\s]+$/, "");
        if (qualification) details.push(qualification);
      }
      if (item.source_last_date) details.push(`Last date: ${dateOnly(item.source_last_date)}`);
    } else {
      if (item.source_opening_date) details.push(`Opens: ${dateOnly(item.source_opening_date)}`);
      if (item.source_last_date) details.push(`Last date: ${dateOnly(item.source_last_date)}`);
      if (!item.source_opening_date && !item.source_last_date && item.notice_date) {
        details.push(`Notice date: ${dateOnly(item.notice_date)}`);
      }
    }
    if (details.length) card.append(element("p", "notice-context notice-key-data", details.join(" · ")));

    if (Array.isArray(item.duplicate_listings) && item.duplicate_listings.length) {
      const alternates = element("div", "notice-duplicate-sources");
      alternates.append(element("span", "notice-duplicate-label", "Other language/source listings:"));
      for (const variant of item.duplicate_listings.slice(0, 3)) {
        const variantLink = element("a", "", variant.source_name || "Alternate listing");
        variantLink.href = safeOfficialUrl(variant.source_article_url);
        variantLink.target = "_blank";
        variantLink.rel = "noopener noreferrer";
        if (variantLink.href) alternates.append(variantLink);
      }
      card.append(alternates);
    }

    const bottom = element("div", "notice-card-bottom");
    const sourceDate = item.article_published_at || item.source_published_date;
    const dateLabel = sourceDate ? `Source date ${dateTime(sourceDate)}` : item.notice_date ? `Notice date ${dateOnly(item.notice_date)}` : "";
    if (dateLabel) bottom.append(element("span", "", dateLabel));
    const link = element("a", "notice-open", "View source ↗");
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
    renderNotices();
  } catch (error) {
    console.error("Unable to load notice feed:", error);
    $("notice-loading").hidden = true;
    $("notice-error").hidden = false;
  }
}

["notice-search", "notice-type", "notice-region", "notice-source-type", "notice-sort", "notice-age"].forEach(id => {
  $(id).addEventListener(id === "notice-search" ? "input" : "change", renderNotices);
});

loadNotices();
