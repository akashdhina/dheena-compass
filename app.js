const today = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Kolkata",
  year: "numeric",
  month: "2-digit",
  day: "2-digit"
}).format(new Date());

let vacancies = [];
let activeStatus = "all";
const $ = id => document.getElementById(id);

const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[char]));

function safeHttpUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" ? url.href : "";
  } catch {
    return "";
  }
}

const statusOf = vacancy => {
  const start = vacancy.applicationStart || "";
  const end = vacancy.applicationEnd || "";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(start) || !/^\d{4}-\d{2}-\d{2}$/.test(end)) return "unavailable";
  if (today < start) return "upcoming";
  if (today <= end) return "open";
  return "closed";
};

const dateFmt = value => {
  const date = new Date(value + "T00:00:00");
  return Number.isNaN(date.getTime())
    ? "Date not published"
    : date.toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", year: "numeric" });
};

function filtered() {
  const query = $("search").value.trim().toLowerCase();
  const list = vacancies.filter(vacancy =>
    (activeStatus === "all" || statusOf(vacancy) === activeStatus)
    && (!query || [
      vacancy.title, vacancy.organisation, vacancy.sector,
      vacancy.qualification, vacancy.location, vacancy.notificationNumber
    ].join(" ").toLowerCase().includes(query))
    && (!$("qualification").value || String(vacancy.qualification || "").toLowerCase().includes($("qualification").value.toLowerCase()))
    && (!$("location").value || vacancy.location === $("location").value)
    && (!$("sector").value || vacancy.sector === $("sector").value)
  );

  const sort = $("sort").value;
  list.sort((a, b) => {
    if (sort === "title") return a.title.localeCompare(b.title);
    if (sort === "closing") return a.applicationEnd.localeCompare(b.applicationEnd);
    return (b.publishedDate || "").localeCompare(a.publishedDate || "");
  });
  return list;
}

function render() {
  const counts = { all: vacancies.length, open: 0, upcoming: 0, closed: 0 };
  vacancies.forEach(vacancy => {
    const status = statusOf(vacancy);
    if (Object.prototype.hasOwnProperty.call(counts, status)) counts[status]++;
  });
  Object.keys(counts).forEach(key => {
    const node = $("count-" + key);
    if (node) node.textContent = counts[key];
  });

  const list = filtered();
  $("results-label").textContent = `Showing ${list.length} of ${vacancies.length} verified vacancy listings`;
  $("job-list").innerHTML = list.map(vacancy => {
    const status = statusOf(vacancy);
    const officialUrl = safeHttpUrl(vacancy.officialNotificationUrl);
    const applyUrl = safeHttpUrl(vacancy.applicationUrl);
    const details = [
      vacancy.qualification ? `Qualification: <b>${escapeHtml(vacancy.qualification)}</b>` : "",
      vacancy.vacancyCount ? `Posts: <b>${escapeHtml(vacancy.vacancyCount)}</b>` : "",
      vacancy.salary ? `Pay: <b>${escapeHtml(vacancy.salary)}</b>` : ""
    ].filter(Boolean).map(value => `<span>${value}</span>`).join("");

    return `
      <article class="job-card">
        <div class="job-top">
          <span class="job-sector">${escapeHtml(vacancy.sector || "Government recruitment")} · ${escapeHtml(vacancy.location || "India")}</span>
          <span class="status ${status}">${status === "open" ? "Open now" : status}</span>
        </div>
        <h3>${escapeHtml(vacancy.title)}</h3>
        <div class="job-org">${escapeHtml(vacancy.organisation)}</div>
        <div class="job-details">${details}</div>
        <div class="job-bottom">
          <span>Closes <b>${dateFmt(vacancy.applicationEnd)}</b></span>
          <span>${officialUrl ? `<a href="${officialUrl}" target="_blank" rel="noopener noreferrer">Official notice ↗</a>` : ""}</span>
        </div>
        ${applyUrl ? `<p class="job-apply"><a href="${applyUrl}" target="_blank" rel="noopener noreferrer">Apply on official portal ↗</a></p>` : ""}
      </article>`;
  }).join("");

  const empty = $("empty");
  empty.hidden = list.length > 0;
  if (vacancies.length === 0) {
    $("empty-title").textContent = "No verified vacancy listings have been published yet.";
    $("empty-description").textContent = "The verification bot checks discovered leads against issuing-organisation notifications. Unclear, blocked or incomplete records remain under review and are not published as vacancies.";
  } else {
    $("empty-title").textContent = "No matching opportunities.";
    $("empty-description").textContent = "Try removing a filter or changing your search.";
  }
}

async function loadVerifiedVacancies() {
  try {
    const response = await fetch("/data/verified-vacancies.json", { cache: "no-store" });
    if (!response.ok) throw new Error(`Vacancy feed returned HTTP ${response.status}`);
    const data = await response.json();
    const run = data.verification_run || {};
    const summary = $("verification-summary");
    if (summary && Number.isFinite(run.leads_checked)) {
      summary.hidden = false;
      summary.textContent = `Automatic verification: checked ${run.leads_checked} recruitment leads · ${run.newly_verified || 0} newly verified · ${run.pending_review || 0} pending review · ${run.leads_without_candidates || 0} leads had no official link to check. Only notices corroborated by an issuing-organisation document, qualification and application dates are published here.`;
    }
    vacancies = Array.isArray(data.vacancies)
      ? data.vacancies.filter(item =>
          item && item.verificationStatus === "verified"
          && item.title && item.organisation
          && /^\d{4}-\d{2}-\d{2}$/.test(item.applicationStart || "")
          && /^\d{4}-\d{2}-\d{2}$/.test(item.applicationEnd || "")
        )
      : [];
  } catch (error) {
    console.error("Unable to load verified vacancy data:", error);
    vacancies = [];
  }
  render();
}

["search", "qualification", "location", "sector", "sort"].forEach(id => {
  $(id).addEventListener(id === "search" ? "input" : "change", render);
});

document.querySelectorAll(".tab").forEach(tab => {
  tab.addEventListener("click", () => {
    activeStatus = tab.dataset.status;
    document.querySelectorAll(".tab").forEach(item => {
      const selected = item === tab;
      item.classList.toggle("selected", selected);
      item.setAttribute("aria-selected", String(selected));
    });
    render();
  });
});

$("reset").addEventListener("click", () => {
  $("search").value = "";
  ["qualification", "location", "sector"].forEach(id => { $(id).value = ""; });
  $("sort").value = "recent";
  activeStatus = "all";
  document.querySelectorAll(".tab").forEach(tab => {
    const selected = tab.dataset.status === "all";
    tab.classList.toggle("selected", selected);
    tab.setAttribute("aria-selected", String(selected));
  });
  render();
});

document.querySelector(".menu-toggle").addEventListener("click", event => {
  const nav = document.querySelector(".main-nav");
  const open = nav.classList.toggle("open");
  event.currentTarget.setAttribute("aria-expanded", String(open));
});

$("year").textContent = today.slice(0, 4);
loadVerifiedVacancies();
