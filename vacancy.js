const $ = id => document.getElementById(id);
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

function safeText(value) {
  if (value === null || value === undefined) return "";
  if (typeof value === "string" || typeof value === "number") return String(value).trim();
  return "";
}

function safeUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" ? url.href : "";
  } catch {
    return "";
  }
}

function makeElement(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function dateLabel(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(value || ""))) return "Not stated in the listing";
  const date = new Date(value + "T00:00:00");
  if (Number.isNaN(date.getTime())) return "Not stated in the listing";
  return date.toLocaleDateString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "long",
    year: "numeric"
  });
}

function applicationStatus(item) {
  const start = item.applicationStart || "";
  const end = item.applicationEnd || "";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(end)) {
    return { key: "unavailable", label: "Closing date not stated" };
  }
  if (today > end) return { key: "closed", label: "Applications closed" };
  if (today === end && /^([01]\d|2[0-3]):[0-5]\d$/.test(item.applicationEndTime || "") && nowTime >= item.applicationEndTime) {
    return { key: "closed", label: "Application deadline has passed" };
  }
  if (!/^\d{4}-\d{2}-\d{2}$/.test(start)) {
    return { key: "check", label: "Confirm application start date in the official notice" };
  }
  if (today < start) return { key: "upcoming", label: "Applications open from " + dateLabel(start) };
  return { key: "open", label: "Applications open" };
}

function hasValue(value) {
  if (Array.isArray(value)) return value.some(hasValue);
  if (value && typeof value === "object") return Object.keys(value).length > 0;
  return safeText(value) !== "";
}

function appendRichValue(parent, value) {
  if (Array.isArray(value)) {
    const list = makeElement("ul", "detail-list");
    value.forEach(entry => {
      if (!hasValue(entry)) return;
      const item = makeElement("li", "", typeof entry === "object" ? Object.entries(entry).map(pair => pair[0] + ": " + safeText(pair[1])).filter(Boolean).join(" — ") : safeText(entry));
      list.append(item);
    });
    if (list.children.length) parent.append(list);
    return;
  }
  if (value && typeof value === "object") {
    const list = makeElement("ul", "detail-list");
    Object.entries(value).forEach(pair => {
      if (!hasValue(pair[1])) return;
      const label = pair[0].replace(/([A-Z])/g, " $1").replace(/^./, character => character.toUpperCase());
      list.append(makeElement("li", "", label + ": " + safeText(pair[1])));
    });
    if (list.children.length) parent.append(list);
    return;
  }
  if (hasValue(value)) parent.append(makeElement("p", "detail-copy", safeText(value)));
}

function addFieldSection(parent, title, fields) {
  const available = fields.filter(field => hasValue(field.value));
  if (!available.length) return;
  const section = makeElement("section", "detail-section");
  section.append(makeElement("h2", "detail-section-title", title));
  available.forEach(field => {
    const row = makeElement("div", "detail-field");
    row.append(makeElement("h3", "detail-field-label", field.label));
    const content = makeElement("div", "detail-field-value");
    appendRichValue(content, field.value);
    row.append(content);
    section.append(row);
  });
  parent.append(section);
}

function addOverview(parent, item) {
  const section = makeElement("section", "detail-section");
  section.append(makeElement("h2", "detail-section-title", "Recruitment overview"));
  const rows = [
    ["Recruiting organisation", item.organisation],
    ["Notification number", item.notificationNumber],
    ["Job location", item.location],
    ["Department / sector", item.sector],
    ["Total vacancies", item.vacancyCount],
    ["Pay / salary", item.salary]
  ];
  const grid = makeElement("dl", "overview-grid");
  rows.forEach(row => {
    if (!hasValue(row[1])) return;
    const cell = makeElement("div", "overview-cell");
    cell.append(makeElement("dt", "", row[0]));
    cell.append(makeElement("dd", "", safeText(row[1])));
    grid.append(cell);
  });
  section.append(grid);
  parent.append(section);
}

function addDates(parent, item) {
  const section = makeElement("section", "detail-section dates-section");
  section.append(makeElement("h2", "detail-section-title", "Important dates"));
  const grid = makeElement("div", "date-grid");
  const dates = [
    ["Notification date", item.publishedDate || item.noticeDate],
    ["Application starts", item.applicationStart],
    ["Last date to apply", item.applicationEnd],
    ["Examination date", item.examDate]
  ];
  dates.forEach(entry => {
    if (!hasValue(entry[1])) return;
    const cell = makeElement("div", "date-cell");
    cell.append(makeElement("span", "", entry[0]));
    cell.append(makeElement("strong", "", dateLabel(entry[1]) + (entry[0] === "Last date to apply" && item.applicationEndTime ? " by " + item.applicationEndTime + " IST" : "")));
    grid.append(cell);
  });
  if (Array.isArray(item.importantDates)) {
    item.importantDates.forEach(entry => {
      if (!entry || typeof entry !== "object" || !hasValue(entry.date)) return;
      const cell = makeElement("div", "date-cell");
      cell.append(makeElement("span", "", safeText(entry.label) || "Important date"));
      cell.append(makeElement("strong", "", dateLabel(entry.date)));
      grid.append(cell);
    });
  }
  section.append(grid);
  parent.append(section);
}

function makeExternalLink(url, label, primary) {
  const link = makeElement("a", primary ? "action-link primary-action" : "action-link", label + " ↗");
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function renderVacancy(item) {
  const root = $("vacancy-content");
  root.replaceChildren();

  const status = applicationStatus(item);
  const heading = makeElement("section", "vacancy-heading");
  const topLine = makeElement("div", "vacancy-heading-top");
  topLine.append(makeElement("span", "vacancy-kicker", "GOVERNMENT RECRUITMENT"));
  topLine.append(makeElement("span", "status " + status.key, status.label));
  heading.append(topLine);
  heading.append(makeElement("h1", "vacancy-title", safeText(item.title) || "Recruitment details"));
  heading.append(makeElement("p", "vacancy-organisation", safeText(item.organisation)));
  if (hasValue(item.notificationNumber)) {
    heading.append(makeElement("p", "vacancy-reference", "Notification No.: " + safeText(item.notificationNumber)));
  }
  root.append(heading);

  const layout = makeElement("div", "vacancy-layout");
  const main = makeElement("div", "vacancy-main");
  addOverview(main, item);
  addDates(main, item);
  addFieldSection(main, "Eligibility and reservation", [
    { label: "Educational qualification", value: item.qualification },
    { label: "Detailed eligibility", value: item.eligibilityDetails },
    { label: "Age limit", value: item.ageLimit },
    { label: "Age relaxation", value: item.ageRelaxation },
    { label: "Experience", value: item.experience },
    { label: "Nationality / domicile", value: item.nationality },
    { label: "Reservation details", value: item.reservationDetails }
  ]);
  addFieldSection(main, "Vacancy and remuneration", [
    { label: "Category-wise vacancy details", value: item.vacancyBreakdown },
    { label: "Pay scale / salary", value: item.salary || item.payScale },
    { label: "Application fee", value: item.applicationFee || item.fee }
  ]);
  addFieldSection(main, "Selection and application process", [
    { label: "Selection process", value: item.selectionProcess },
    { label: "Application mode", value: item.applicationMode },
    { label: "Documents required", value: item.documentsRequired },
    { label: "How to apply", value: item.howToApply }
  ]);
  if (hasValue(item.additionalInstructions)) {
    addFieldSection(main, "Additional instructions", [
      { label: "Important information", value: item.additionalInstructions }
    ]);
  }
  if (!main.children.length) {
    main.append(makeElement("p", "detail-copy", "Refer to the original notification for complete recruitment conditions."));
  }

  const aside = makeElement("aside", "vacancy-aside");
  const links = makeElement("section", "official-links-card");
  links.append(makeElement("h2", "", "Official links"));
  const notificationUrl = safeUrl(item.officialNotificationUrl);
  const applicationUrl = safeUrl(item.applicationUrl);
  const applicationFormUrl = safeUrl(item.applicationFormUrl);
  if (notificationUrl) {
    links.append(makeExternalLink(notificationUrl, "Read official notification", true));
  } else {
    links.append(makeElement("p", "detail-copy", "The original notification link is not available in this listing. Visit the recruiting organisation’s official website."));
  }
  if (applicationUrl) {
    links.append(makeExternalLink(applicationUrl, "Open application portal", false));
  }
  if (applicationFormUrl) {
    links.append(makeExternalLink(applicationFormUrl, "Download application form", false));
  }
  const note = makeElement("p", "official-links-note", "Read the original notice carefully and confirm eligibility, dates, fees and instructions before applying.");
  links.append(note);
  aside.append(links);

  const reminder = makeElement("section", "applicant-reminder");
  reminder.append(makeElement("h2", "", "Before you apply"));
  appendRichValue(reminder, [
    "Check the complete eligibility conditions.",
    "Confirm the application closing date.",
    "Use only the official application portal."
  ]);
  aside.append(reminder);

  layout.append(main);
  layout.append(aside);
  root.append(layout);

  const back = makeElement("a", "back-to-jobs", "← Back to all vacancies");
  back.href = "/#opportunities";
  root.append(back);
}

async function loadVacancy() {
  $("year").textContent = today.slice(0, 4);
  const menuButton = document.querySelector(".menu-toggle");
  menuButton.addEventListener("click", event => {
    const nav = document.querySelector(".main-nav");
    const open = nav.classList.toggle("open");
    event.currentTarget.setAttribute("aria-expanded", String(open));
  });

  const id = new URLSearchParams(window.location.search).get("id");
  if (!id || !/^[a-f0-9]{8,64}$/i.test(id)) {
    $("vacancy-loading").hidden = true;
    $("vacancy-error").hidden = false;
    $("vacancy-error-title").textContent = "Vacancy not found.";
    $("vacancy-error-message").textContent = "The vacancy link is missing or invalid. Return to the government jobs page to browse available listings.";
    return;
  }

  try {
    const response = await fetch("/data/verified-vacancies.json", { cache: "no-store" });
    if (!response.ok) throw new Error("The vacancy feed is temporarily unavailable.");
    const data = await response.json();
    const items = Array.isArray(data.vacancies) ? data.vacancies : [];
    const item = items.find(entry =>
      entry && entry.id === id
      && entry.verificationStatus === "verified" && (entry.qualityStatus === "passed" || entry.qualityStatus === "manual-approved")
      && entry.fieldEvidence && entry.title && entry.organisation
    );
    $("vacancy-loading").hidden = true;
    if (!item) {
      $("vacancy-error").hidden = false;
      $("vacancy-error-title").textContent = "Vacancy not found.";
      $("vacancy-error-message").textContent = "This vacancy is not currently available in the published listings. Return to the jobs page to view other opportunities.";
      return;
    }
    document.title = safeText(item.title) + " — Vacancy Details | Dheena’s Compass";
    renderVacancy(item);
  } catch (error) {
    console.error("Unable to load vacancy details:", error);
    $("vacancy-loading").hidden = true;
    $("vacancy-error").hidden = false;
    $("vacancy-error-title").textContent = "Vacancy details are temporarily unavailable.";
    $("vacancy-error-message").textContent = "Please try again later or visit the recruiting organisation’s official website.";
  }
}

loadVacancy();
