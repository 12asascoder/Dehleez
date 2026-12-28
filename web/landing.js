// The entrance: scrolling opens the doors and walks through them into the garden.
const $ = (id) => document.getElementById(id);
const view = $("viewport");
const garden = $("garden");
const portal = $("portal");
const inside = $("inside");
const frame = portal.parentElement;
const outside = [...view.querySelectorAll("header, .intro, .scroll")];
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const clamp = (x) => Math.min(1, Math.max(0, x));
const smooth = (x) => clamp(x) ** 2 * (3 - 2 * clamp(x));

// ---------- walking through the gate ----------

let W, H, ox, oy, pw, ph, dx, dy, distance;
let ride = 0;
let previous = -1;

function measure() {
  if (!view.clientWidth) return; // another screen is showing
  W = view.clientWidth;
  H = view.clientHeight;
  distance = $("gates").offsetTop;
  ox = frame.offsetLeft;
  oy = frame.offsetTop;
  // The doorway's size and centre within the picture
  pw = frame.offsetWidth * 0.2424;
  ph = frame.offsetHeight * 0.537;
  dx = frame.offsetWidth * 0.7186;
  dy = frame.offsetHeight * 0.5845;
  previous = -1;
  render();
}

function render() {
  if (!distance) return;
  const progress = clamp(scrollY / distance);
  if (previous === progress) return;
  previous = progress;
  const p = reduced.matches ? Number(progress > 0.45) : progress;
  const pan = smooth((p - 0.18) / 0.48);
  const push = smooth((p - 0.17) / 0.62);
  const factor = Math.max((W / pw) * 1.13, (H / ph) * 1.55) ** push;
  const x = (ox + dx) * (1 - pan) + (pan * W) / 2;
  const y = (oy + dy) * (1 - pan) + (pan * H) / 2;
  const w = pw * factor;
  const h = ph * factor;
  const fade = 1 - smooth(p / 0.3);
  const appear = smooth((p - 0.7) / 0.26);
  view.style.setProperty("--zoom", `translate3d(${x - ox - dx * factor}px,${y - oy - dy * factor}px,0) scale(${factor})`);
  view.style.setProperty("--open", `${12 + 89 * smooth(p / 0.42)}deg`);
  view.style.setProperty("--reveal", appear);
  view.style.setProperty("--intro", fade);
  view.style.setProperty("--rise", `${(1 - appear) * 40}px`);
  garden.style.clipPath = p > 0.79 ? "none"
    : `inset(${y - h / 2}px ${W - x - w / 2}px ${H - y - h / 2}px ${x - w / 2}px round ${w / 2}px ${w / 2}px 0 0 / ${h * 0.4}px ${h * 0.4}px 0 0)`;
  garden.style.backgroundPosition = `${50 + 16 * (1 - push)}% center`;
  for (const el of outside) {
    el.style.opacity = fade;
    el.inert = fade < 0.2;
  }
  portal.inert = p > 0.68;
  frame.style.visibility = p > 0.79 ? "hidden" : "visible";
  inside.inert = appear < 0.45;
}

function travel(forward) {
  cancelAnimationFrame(ride);
  const to = forward ? distance : 0;
  const from = scrollY;
  const begin = performance.now();
  const duration = reduced.matches ? 1 : Math.max(650, (Math.abs(from - to) / distance) * 1900);
  ride = requestAnimationFrame(function step(now) {
    const t = clamp((now - begin) / duration);
    scrollTo({ top: from + (to - from) * (0.5 - 0.5 * Math.cos(t * Math.PI)), behavior: "instant" });
    render();
    if (t < 1) ride = requestAnimationFrame(step);
    else (forward ? inside.querySelector("button") : view.querySelector("h1")).focus({ preventScroll: true });
  });
}

for (const event of ["wheel", "touchstart", "keydown", "pointerdown"]) {
  addEventListener(event, () => cancelAnimationFrame(ride), { passive: true });
}
addEventListener("scroll", render, { passive: true });
addEventListener("resize", measure);
for (const link of document.querySelectorAll('#screen-home a[href="#gates"]')) {
  link.addEventListener("click", (event) => {
    if (scrollY > distance) return;
    event.preventDefault();
    travel(true);
  });
}
portal.addEventListener("click", () => travel(true));
portal.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  event.preventDefault();
  travel(true);
});
$("explore").addEventListener("click", () => travel(true));
inside.querySelector(".back").addEventListener("click", () => travel(false));
$("menu").addEventListener("click", () => $("nav").classList.toggle("show"));
$("nav").addEventListener("click", () => $("nav").classList.remove("show"));

// Called whenever the landing page comes back on screen
export function showLanding(anchor) {
  measure();
  const target = anchor && document.getElementById(anchor);
  if (target) target.scrollIntoView({ behavior: "instant" });
  else scrollTo({ top: 0, behavior: "instant" });
  render();
}

// ---------- the four gates ----------

const pages = document.documentElement.dataset.site === "pages";
const buttons = [...$("choices").querySelectorAll("button")];
let chosen = "door";
let words = (key) => key;

const SOLID = {
  call: ["M20 70 Q20 22 68 22H154Q202 22 202 70V116Q202 164 154 164H101L57 196L61 164Q20 164 20 116Z",
    '<path stroke="#ffcc76" stroke-linecap="round" stroke-width="10" d="M63 86v15m24-39v57m24-45v32m24-50v69m24-43v20"/>'],
  vendor: ["M10 55 Q10 38 25 38H87L113 60H190Q208 60 208 80V166Q208 183 191 183H25Q10 183 10 166Z",
    '<path d="M30 90V50H184V90" fill="#fff4d9"/><path d="M10 100Q10 82 24 82H193Q208 82 208 100V169Q208 183 193 183H24Q10 183 10 169Z" fill="url(#glaze)" stroke="#e8b764" stroke-width="3"/><circle cx="154" cy="128" r="24" fill="none" stroke="#f2bc5c" stroke-width="8"/><path stroke="#f2bc5c" stroke-width="10" stroke-linecap="round" d="M171 145l18 20"/>'],
  approve: ["M110 8Q151 38 193 38V92Q193 170 110 207Q27 170 27 92V38Q69 38 110 8Z",
    '<path d="M68 102L99 134L154 76" fill="none" stroke="#fcd179" stroke-linecap="round" stroke-linejoin="round" stroke-width="15"/>'],
};
const GLAZE = '<defs><linearGradient id="glaze" x2="0.8" y2="1"><stop stop-color="#368579"/><stop offset="1" stop-color="#042620"/></linearGradient></defs>';

// Depth comes from sixteen flat layers. Only fixed drawings go through innerHTML here.
function sculpt(gate) {
  const object = $("object");
  object.className = gate === "door" ? "" : "other";
  if (gate === "door") {
    object.innerHTML = "<div>↑↑</div><div></div><div></div><div></div>";
    return;
  }
  const [shape, trim] = SOLID[gate];
  object.innerHTML = Array.from({ length: 16 }, (_, i) => {
    const top = i === 15;
    return `<svg viewBox="0 0 220 220">${top ? GLAZE : ""}<path d="${shape}" fill="${top ? "url(#glaze)" : i < 4 ? "#945322" : "#d79843"}" stroke="${top ? "#ffd781" : "#b78239"}" stroke-width="4"/>${top ? trim : ""}</svg>`;
  }).join("");
  [...object.children].forEach((layer, i) => (layer.style.transform = `translateZ(${i * 1.5}px)`));
}

function choose(gate) {
  chosen = gate;
  for (const button of buttons) {
    const open = button.dataset.gate === gate;
    button.classList.toggle("active", open);
    button.setAttribute("aria-expanded", open);
    button.nextElementSibling.hidden = !open;
  }
  sculpt(gate);
  const label = { door: "tryDelivery", call: "tryCall", vendor: "tryVendor", approve: "tryApprove" }[gate];
  const recorded = gate === "door"; // on GitHub Pages only this gate can be shown
  $("launch").textContent = words(!pages ? label : recorded ? "watch" : "downloadAgent");
  $("launch").href = pages && !recorded ? "#download" : `#${gate}`;
}
for (const button of buttons) button.addEventListener("click", () => choose(button.dataset.gate));

export function translateLanding(t) {
  words = t;
  choose(chosen);
}

// ---------- light and dark, notices, small movements ----------

const themes = document.querySelectorAll("[data-night]");
function setNight(night) {
  document.body.classList.toggle("night", night);
  for (const button of themes) button.setAttribute("aria-pressed", button.dataset.night === String(night));
  localStorage.setItem("night", night);
}
for (const button of themes) button.addEventListener("click", () => setNight(button.dataset.night === "true"));
setNight(localStorage.getItem("night") === "true");

const info = $("info");
for (const button of document.querySelectorAll("[data-info]")) {
  button.addEventListener("click", () => {
    const { info: topic } = button.dataset;
    info.querySelector("h3").textContent = words(`${topic}Title`);
    info.querySelector("p").textContent = words(topic === "privacy" && pages ? "privacyPages" : `${topic}Text`);
    info.showModal();
  });
}
info.querySelector("button").addEventListener("click", () => info.close());

for (let i = 0; i < 26; i++) {
  const spark = document.createElement("span");
  spark.className = "spark";
  Object.assign(spark.style, {
    width: `${2 + (i % 4)}px`, aspectRatio: "1", left: `${Math.random() * 110 - 5}%`,
    top: `${50 + Math.random() * 52}%`, animationDelay: `-${Math.random() * 6}s`,
  });
  portal.append(spark);
}

if (!reduced.matches) {
  const seen = new IntersectionObserver((entries) => {
    for (const entry of entries) if (entry.isIntersecting) entry.target.classList.remove("waiting");
  });
  for (const el of document.querySelectorAll(".wrap")) {
    el.classList.add("waiting");
    seen.observe(el);
  }
  const word = document.querySelector(".word");
  const foot = document.querySelector("footer");
  const lift = () => {
    if (!word.offsetHeight) return;
    const d = clamp((foot.getBoundingClientRect().bottom - innerHeight) / word.offsetHeight);
    word.style.setProperty("--lift", `${d * 63}%`);
    word.style.setProperty("--tilt", `${d * 36}deg`);
  };
  addEventListener("scroll", lift, { passive: true });
  addEventListener("resize", lift);
}
