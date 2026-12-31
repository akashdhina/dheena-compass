const $ = id => document.getElementById(id);

function indiaToday() {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit"
  }).format(new Date());
}

function parseDateOnly(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(value || ""))) return null;
  const pieces = value.split("-").map(Number);
  const date = new Date(Date.UTC(pieces[0], pieces[1] - 1, pieces[2]));
  if (date.getUTCFullYear() !== pieces[0] ||
      date.getUTCMonth() !== pieces[1] - 1 ||
      date.getUTCDate() !== pieces[2]) return null;
  return date;
}

function addMonthsClamped(date, months) {
  const targetMonthIndex = date.getUTCMonth() + months;
  const year = date.getUTCFullYear() + Math.floor(targetMonthIndex / 12);
  const month = ((targetMonthIndex % 12) + 12) % 12;
  const lastDay = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  return new Date(Date.UTC(year, month, Math.min(date.getUTCDate(), lastDay)));
}

function ageAt(dob, asOf) {
  let years = asOf.getUTCFullYear() - dob.getUTCFullYear();
  let anniversary = addMonthsClamped(dob, years * 12);
  if (anniversary > asOf) {
    years -= 1;
    anniversary = addMonthsClamped(dob, years * 12);
  }
  let months = 0;
  while (months < 11 && addMonthsClamped(anniversary, months + 1) <= asOf) months += 1;
  const monthAnniversary = addMonthsClamped(anniversary, months);
  const days = Math.floor((asOf.getTime() - monthAnniversary.getTime()) / 86400000);
  return { years, months, days };
}

function setResult(node, message, kind) {
  node.hidden = false;
  node.className = "tool-result" + (kind ? " " + kind : "");
  node.textContent = message;
}

function integerOrNull(value) {
  if (String(value).trim() === "") return null;
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed >= 0 ? parsed : NaN;
}

$("age-cutoff").value = indiaToday();

$("age-form").addEventListener("submit", event => {
  event.preventDefault();
  const result = $("age-result");
  const dob = parseDateOnly($("dob").value);
  const cutoff = parseDateOnly($("age-cutoff").value);
  if (!dob || !cutoff) {
    setResult(result, "Enter a valid date of birth and cut-off date.", "error");
    return;
  }
  if (dob > cutoff) {
    setResult(result, "The date of birth cannot be later than the cut-off date.", "error");
    return;
  }
  const minimum = integerOrNull($("min-age").value);
  const maximum = integerOrNull($("max-age").value);
  const relaxation = integerOrNull($("age-relax").value);
  if (Number.isNaN(minimum) || Number.isNaN(maximum) || Number.isNaN(relaxation)) {
    setResult(result, "Age limits and relaxation must be whole numbers greater than or equal to zero.", "error");
    return;
  }
  const effectiveMaximum = maximum === null ? null : maximum + (relaxation || 0);
  if (minimum !== null && effectiveMaximum !== null && minimum > effectiveMaximum) {
    setResult(result, "The minimum age cannot exceed the maximum age after relaxation.", "error");
    return;
  }
  const age = ageAt(dob, cutoff);
  const lines = [
    "Age on cut-off date: " + age.years + " years, " + age.months + " months and " + age.days + " days.",
    "Completed age: " + age.years + " years."
  ];
  if (minimum === null && maximum === null) {
    lines.push("Enter the minimum and/or maximum age from the notification to check eligibility.");
    setResult(result, lines.join("\n"), "");
    return;
  }
  const minimumPassed = minimum === null || age.years >= minimum;
  const maximumPassed = effectiveMaximum === null || age.years <= effectiveMaximum;
  if (minimumPassed && maximumPassed) {
    lines.push("Age condition: within the entered limit.");
    if (effectiveMaximum !== null && relaxation > 0) {
      lines.push("Maximum age used: " + maximum + " + " + relaxation + " relaxation = " + effectiveMaximum + " years.");
    }
    setResult(result, lines.join("\n"), "success");
  } else {
    if (!minimumPassed) lines.push("Minimum age not met: " + minimum + " years required.");
    if (!maximumPassed) lines.push("Maximum age exceeded: " + effectiveMaximum + " years allowed after entered relaxation.");
    setResult(result, lines.join("\n"), "error");
  }
});

$("percentage-form").addEventListener("submit", event => {
  event.preventDefault();
  const result = $("percentage-result");
  const obtained = Number($("marks-obtained").value);
  const total = Number($("marks-total").value);
  if (!Number.isFinite(obtained) || !Number.isFinite(total) || total <= 0 || obtained < 0 || obtained > total) {
    setResult(result, "Enter valid marks. Marks obtained must be between zero and the maximum marks.", "error");
    return;
  }
  const percentage = (obtained / total) * 100;
  setResult(result, "Percentage: " + percentage.toFixed(2) + "%\nMarks: " + obtained + " out of " + total + ".", "success");
});

$("date-form").addEventListener("submit", event => {
  event.preventDefault();
  const result = $("date-result");
  const target = parseDateOnly($("target-date").value);
  const today = parseDateOnly(indiaToday());
  if (!target || !today) {
    setResult(result, "Select a valid target date.", "error");
    return;
  }
  const days = Math.round((target.getTime() - today.getTime()) / 86400000);
  if (days === 0) setResult(result, "The selected date is today in India.", "success");
  else if (days > 0) setResult(result, days + " calendar days remaining.", "success");
  else setResult(result, Math.abs(days) + " calendar days have passed since the selected date.", "");
});

$("year").textContent = indiaToday().slice(0, 4);
const menuButton = document.querySelector(".menu-toggle");
menuButton.addEventListener("click", event => {
  const nav = document.querySelector(".main-nav");
  const open = nav.classList.toggle("open");
  event.currentTarget.setAttribute("aria-expanded", String(open));
});
