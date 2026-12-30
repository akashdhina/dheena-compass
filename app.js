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
  if (!/^\d{4}-\d{2}-\d{2}$/.test(end)) return "unavailable";
  if (today > end) return "closed";
  if (today === end && /^([01]\d|2[0-3]):[0-5]\d$/.test(vacancy.applicationEndTime || "") && nowTime >= vacancy.applicationEndTime) return "closed";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(start)) return "check";
  if (today < start) return "upcoming";
  return "open";
};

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
    && (!$("location").value || (String(vacancy.location || "").toLowerCase().includes("tamil nadu") ? $("location").value === "Tamil Nadu" : $("location").value === "All India"))
    && (!$("district").value || String(vacancy.location || "").toLowerCase().includes($("district").value.toLowerCase()))
    && (!$("sector").value || vacancy.sector === $("sector").value)
  );

  const sort = $("sort").value;
  list.sort((a, b) => {
    if (sort === "title") return String(a.title || "").localeCompare(String(b.title || ""));
    if (sort === "closing") return String(a.applicationEnd || "").localeCompare(String(b.applicationEnd || ""));
    return String(b.publishedDate || "").localeCompare(String(a.publishedDate || ""));
  });
  return list;
}

function render() {
  const counts = { all: vacancies.length, open: 0, upcoming: 0, check: 0, closed: 0 };
  vacancies.forEach(vacancy => {
    const status = statusOf(vacancy);
    if (Object.prototype.hasOwnProperty.call(counts, status)) counts[status]++;
  });
  Object.keys(counts).forEach(key => {
    const node = $("count-" + key);
    if (node) node.textContent = counts[key];
  });

  const list = filtered();
  $("results-label").textContent = "Showing " + list.length + " of " + vacancies.length + " verified vacancies";
  $("job-list").innerHTML = list.map(vacancy => {
    const status = statusOf(vacancy);
    const detailUrl = vacancy.id ? "/vacancy.html?id=" + encodeURIComponent(vacancy.id) : "";
    const qualification = vacancy.qualification
      ? '<span><small>Qualification</small><b>' + escapeHtml(vacancy.qualification) + '</b></span>'
      : "";
    const posts = vacancy.vacancyCount
      ? '<span><small>Vacancies</small><b>' + escapeHtml(vacancy.vacancyCount) + '</b></span>'
      : "";
    const salary = vacancy.salary
      ? '<span><small>Pay</small><b>' + escapeHtml(vacancy.salary) + '</b></span>'
      : "";
    const facts = [qualification, posts, salary].filter(Boolean).join("");
    const heading = escapeHtml(vacancy.title || "Government recruitment");
    const organisation = escapeHtml(vacancy.organisation || "Recruiting organisation not stated");
    const sector = escapeHtml(vacancy.sector || "Government recruitment");
    const location = escapeHtml(vacancy.location || "India");
    const closingDate = dateFmt(vacancy.applicationEnd)
      + (vacancy.applicationEndTime ? " · " + vacancy.applicationEndTime + " IST" : "");
    const daysLeft = Math.ceil((new Date(vacancy.applicationEnd + "T23:59:59+05:30").getTime() - Date.now()) / 86400000);
    const deadlineClass = status === "open" && daysLeft <= 3 ? " deadline-soon" : "";
    const deadlineHint = status === "open" && daysLeft >= 0 && daysLeft <= 3
      ? `<span class="deadline-flag">${daysLeft === 0 ? "Closes today" : `${daysLeft} day${daysLeft === 1 ? "" : "s"} left`}</span>` : "";

    return '<article class="job-card vacancy-card">' +
      '<div class="job-top vacancy-card-top">' +
        '<span class="job-sector">' + sector + ' · ' + location + '</span>' +
        '<span class="status ' + status + '">' + statusLabel(status) + '</span>' +
      '</div>' +
      '<a class="vacancy-card-main" href="' + escapeHtml(detailUrl || "/") + '"' + (detailUrl ? "" : ' aria-disabled="true"') + '>' +
        '<h3>' + heading + '</h3>' +
        '<div class="job-org">' + organisation + '</div>' +
        (facts ? '<div class="vacancy-facts">' + facts + '</div>' : '') +
      '</a>' +
      '<div class="vacancy-card-footer' + deadlineClass + '">' +
        '<span class="vacancy-closing"><small>Last date to apply</small><b>' + escapeHtml(closingDate) + '</b>' + deadlineHint + '</span>' +
        (detailUrl ? '<a class="vacancy-details-link" href="' + escapeHtml(detailUrl) + '">View full details <span aria-hidden="true">↗</span></a>' : '<span class="vacancy-details-link muted-link">Details unavailable</span>') +
      '</div>' +
    '</article>';
  }).join("");

  const empty = $("empty");
  empty.hidden = list.length > 0;
  if (vacancies.length === 0) {
    $("empty-title").textContent = "No verified vacancies are listed at present.";
    $("empty-description").textContent = "Please check the recruitment updates page and the original websites of recruiting organisations for current notices.";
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
          item && item.verificationStatus === "verified"
          && item.id && item.title && item.organisation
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
