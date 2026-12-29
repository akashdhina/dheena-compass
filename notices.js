const $ = id => document.getElementById(id);
const state = { notices: [] };

function safeDate(value) {
  if (!value) return "Detection date unavailable";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Detection date unavailable";
  return date.toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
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
  const sort = $("notice-sort").value;

  const items = state.notices.filter(item => {
    const haystack = [item.title, item.source_name, item.region, item.notice_type, item.source_context].join(" ").toLowerCase();
    return (!query || haystack.includes(query))
      && (!type || item.notice_type === type)
      && (!region || item.region === region);
  });

  items.sort((a, b) => {
    if (sort === "title") return (a.title || "").localeCompare(b.title || "");
    const comparison = new Date(a.detected_at || 0) - new Date(b.detected_at || 0);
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
    if (item.source_context) card.append(element("p", "notice-context", item.source_context));
    const bottom = element("div", "notice-card-bottom");
    bottom.append(element("span", "", `Detected ${safeDate(item.detected_at)}`));
    const link = element("a", "notice-open", "Open official notice ↗");
    link.href = item.official_url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    bottom.append(link);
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
    if (data.generated_at) $("notice-updated").textContent = `Feed generated ${safeDate(data.generated_at)}`;
    renderNotices();
  } catch (error) {
    console.error("Unable to load notice feed:", error);
    $("notice-loading").hidden = true;
    $("notice-error").hidden = false;
  }
}

["notice-search", "notice-type", "notice-region", "notice-sort"].forEach(id => {
  $(id).addEventListener(id === "notice-search" ? "input" : "change", renderNotices);
});

loadNotices();
