const now = new Date();
const today = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Kolkata",
  year: "numeric",
  month: "2-digit",
  day: "2-digit"
}).format(now);
const nowTime = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23"
}).format(now);

let vacancies = [];
let activeStatus = "open";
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
  if (!/^\d{4}-\d{2}-\d{2}$/.test(end)) return "unavailable";
  if (today > end) return "closed";
  if (today === end && /^([01]\d|2[0-3]):[0-5]\d$/.test(vacancy.applicationEndTime || "") && nowTime >= vacancy.applicationEndTime) return "closed";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(start)) return "check";
  if (today < start) return "upcoming";
  return "open";
};

function displayQualification(value) {
  const text = String(value || "").trim();
  if (!text) return "Refer to official notification";
  const documentInstruction = /(self[- ]attested copies|filled[- ]in applications?|accompanied by|birth[, ]+mark sheets|community certificate|total marks obtained|copies of all educational|documents on educational qualifications|any other courses completed)/i;
  return documentInstruction.test(text) ? "See official notification" : text;
}

function matchesCoverage(vacancy, selected) {
  if (!selected) return true;
  const value = String(vacancy.location || vacancy.region || "").toLowerCase();
  const isTamilNadu = /tamil\\s*nadu|tamilnadu|\\btn\\b/.test(value);
  const isAllIndia = /all india|pan india|india/.test(value) && !isTamilNadu;
  return selected === "Tamil Nadu" ? isTamilNadu : isAllIndia;
}

function addedDate(vacancy) {
  return vacancy.verifiedAt || vacancy.detectedAt || vacancy.publishedDate || vacancy.noticeDate || "";
}

const statusLabel = status => ({
  open: "Applications open",
  upcoming: "Upcoming",
  check: "Confirm dates in notice",
  closed: "Applications closed",
  unavailable: "Dates unavailable"
}[status] || "Status unavailable");

const dateFmt = value => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(value || ""))) return "Date not stated";
  const date = new Date(value + "T00:00:00");
  return Number.isNaN(date.getTime())
    ? "Date not stated"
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
    && matchesCoverage(vacancy, $("location").value)
    && (!$("district").value || String(vacancy.location || "").toLowerCase().includes($("district").value.toLowerCase()))
    && (!$("sector").value || vacancy.sector === $("sector").value)
  );

  const sort = $("sort").value;
  list.sort((a, b) => {
    if (sort === "title") return String(a.title || "").localeCompare(String(b.title || ""));
    if (sort === "closing") return String(a.applicationEnd || "").localeCompare(String(b.applicationEnd || ""));
    return String(addedDate(b)).localeCompare(String(addedDate(a)));
  });
  return list;
}

function render() {
  const counts = { all: vacancies.length, open: 0, upcoming: 0, check: 0, closed: 0 };
  let knownPosts = 0;
  let totalPosts = 0;
  vacancies.forEach(vacancy => {
    const status = statusOf(vacancy);
    if (Object.prototype.hasOwnProperty.call(counts, status)) counts[status]++;
    const count = Number(String(vacancy.vacancyCount || "").replace(/,/g, ""));
    if (Number.isFinite(count) && count > 0) {
      knownPosts++;
      totalPosts += count;
    }
  });
  Object.keys(counts).forEach(key => {
    const node = $("count-" + key);
    if (node) node.textContent = counts[key];
  });
  $("glance-total").textContent = vacancies.length;
  $("glance-open").textContent = counts.open;
  $("glance-upcoming").textContent = counts.upcoming;
  $("glance-posts").textContent = knownPosts ? totalPosts.toLocaleString("en-IN") : "Not stated";

  const list = filtered();
  $("results-label").textContent = activeStatus === "open"
    ? "Showing " + list.length + " currently open of " + vacancies.length + " published recruitment notices"
    : "Showing " + list.length + " of " + vacancies.length + " published recruitment notices";
  $("job-list").innerHTML = list.map((vacancy, index) => {
    const status = statusOf(vacancy);
    const detailUrl = vacancy.id ? "/vacancy.html?id=" + encodeURIComponent(vacancy.id) : "";
    const officialUrl = safeHttpUrl(vacancy.officialNotificationUrl);
    const qualification = displayQualification(vacancy.qualification);
    const postCount = vacancy.vacancyCount || "Not stated";
    const closingDate = dateFmt(vacancy.applicationEnd)
      + (vacancy.applicationEndTime ? " · " + vacancy.applicationEndTime + " IST" : "");
    const urgent = status === "open" && Math.ceil((new Date(vacancy.applicationEnd + "T23:59:59+05:30").getTime() - Date.now()) / 86400000) <= 3;
    const statusText = statusLabel(status);
    const postTitle = escapeHtml(vacancy.title || "Recruitment notice");
    const organisation = escapeHtml(vacancy.organisation || "Organisation not stated");
    const location = escapeHtml(vacancy.location || "India");
    return '<tr>' +
      '<td class="glance-number">' + (index + 1) + '</td>' +
      '<td class="glance-post"><a href="' + escapeHtml(detailUrl || "/") + '">' + postTitle + '</a><span>' + organisation + ' · ' + location + '</span></td>' +
      '<td class="glance-post-count">' + escapeHtml(postCount) + '</td>' +
      '<td class="glance-qualification">' + escapeHtml(qualification) + '</td>' +
      '<td class="glance-deadline"><b>' + escapeHtml(closingDate) + '</b><span class="status ' + status + '">' + escapeHtml(statusText) + '</span>' + (urgent ? '<small class="deadline-flag">Closing soon</small>' : '') + '</td>' +
      '<td>' + (officialUrl ? '<a class="glance-notice-link" href="' + escapeHtml(officialUrl) + '" target="_blank" rel="noopener">View notice ↗</a>' : '<span class="muted-link">Not available</span>') + '</td>' +
    '</tr>';
  }).join("");

  const empty = $("empty");
  empty.hidden = list.length > 0;
  if (vacancies.length === 0) {
    $("empty-title").textContent = "No verified vacancies are listed at present.";
    $("empty-description").textContent = "Please check recruitment updates and the original websites of recruiting organisations.";
  } else if (activeStatus === "open") {
    $("empty-title").textContent = "No verified applications are open right now.";
    $("empty-description").textContent = "Check Upcoming, Check dates or the Recruitment radar for other notices.";
  } else {
    $("empty-title").textContent = "No matching opportunities.";
    $("empty-description").textContent = "Try removing a filter or changing your search.";
  }
}

async function loadVerifiedVacancies() {
  try {
    const response = await fetch("/data/verified-vacancies.json", { cache: "no-store" });
    if (!response.ok) throw new Error("Vacancy feed returned HTTP " + response.status);
    const data = await response.json();
    vacancies = Array.isArray(data.vacancies)
      ? data.vacancies.filter(item =>
          item && item.verificationStatus === "verified" && (item.qualityStatus === "passed" || item.qualityStatus === "manual-approved")
          && item.fieldEvidence && item.id && item.title && item.organisation
          && /^\d{4}-\d{2}-\d{2}$/.test(item.applicationEnd || "")
        )
      : [];
  } catch (error) {
    console.error("Unable to load verified vacancy data:", error);
    vacancies = [];
  }
  render();
}

["search", "qualification", "location", "district", "sector", "sort"].forEach(id => {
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
  ["qualification", "location", "district", "sector"].forEach(id => { $(id).value = ""; });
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
