const $ = (id) => document.getElementById(id);
const typed = $("typed"), drawn = $("drawn"), reset = $("reset"), tabs = document.querySelector(".tabs");
const texts = EXAMPLES.map(([, text]) => text);
let at = 0;

// Colour codes and tabs come along when you copy from a terminal. The font knows neither.
const clean = (text) => text.replace(/\x1b\[[0-9;]*[A-Za-z]/g, "").replace(/\r/g, "").replace(/\t/g, "    ");

function draw() {
  texts[at] = typed.value;
  drawn.textContent = clean(typed.value) + "\n";
  reset.hidden = typed.value === EXAMPLES[at][1];
}

function show(n, focus) {
  at = n;
  typed.value = texts[n];
  typed.scrollTop = typed.scrollLeft = drawn.scrollLeft = 0;
  [...tabs.children].forEach((tab, i) => {
    tab.setAttribute("aria-selected", i === n);
    tab.tabIndex = i === n ? 0 : -1;
  });
  $("bench").setAttribute("aria-labelledby", `tab${n}`);
  const { offsetLeft, offsetWidth } = tabs.children[n];
  if (offsetLeft < tabs.scrollLeft || offsetLeft + offsetWidth > tabs.scrollLeft + tabs.clientWidth) tabs.scrollLeft = offsetLeft - 24;
  if (focus) tabs.children[n].focus();
  draw();
}

EXAMPLES.forEach(([name], n) => {
  const tab = Object.assign(document.createElement("button"), { type: "button", id: `tab${n}`, textContent: name });
  tab.setAttribute("role", "tab");
  tab.setAttribute("aria-controls", "bench");
  tab.addEventListener("click", () => show(n));
  tabs.append(tab);
});
tabs.addEventListener("keydown", (e) => {
  const last = EXAMPLES.length - 1;
  const to = { ArrowRight: at === last ? 0 : at + 1, ArrowLeft: at ? at - 1 : last, Home: 0, End: last }[e.key];
  if (to === undefined) return;
  e.preventDefault();
  show(to, true);
});

typed.addEventListener("input", draw);
reset.addEventListener("click", () => {
  typed.value = EXAMPLES[at][1];
  draw();
  typed.focus();
});
document.querySelectorAll("[name=font]").forEach((radio) => radio.addEventListener("change", () => {
  drawn.className = radio.value;
  $("says").textContent = radio.value === "off" ? "The same text in your system's code font" : `The same text in ${radio.nextElementSibling.textContent}`;
}));
document.querySelectorAll("[data-copy]").forEach((button) => button.addEventListener("click", async () => {
  const done = await navigator.clipboard.writeText($(button.dataset.copy).textContent).then(() => "Copied", () => "Select it to copy");
  $("status").textContent = button.textContent = done;
  setTimeout(() => { button.textContent = "Copy"; $("status").textContent = ""; }, 1600);
}));
show(0);
