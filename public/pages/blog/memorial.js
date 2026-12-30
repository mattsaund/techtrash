// Rebel's page (?rebel). His picture with his nicknames around it, his dates and a
// treat counter everyone shares. No headline panel, and .is-memorial (index.html)
// drops the planets and the footer. Return to Site is the way back, so it's at both ends.

import { titled, to } from "./site.js";
import { api, el, plural } from "./util.js";

const TREATS = "/api/blog/treats";
const LEAVE = "Leave a Treat";

// His nicknames, one for each of the site's six hues. They float in the space left
// and right of his picture. across and down are % of that space.
const LEFT = [
  { name: "Rebeldude", hue: "hue-3", across: 55, down: 10 },
  { name: "Rebs", hue: "hue-2", across: 20, down: 44 },
  { name: "Ribblet", hue: "hue-4", across: 70, down: 80 },
];
const RIGHT = [
  { name: "RedBull", hue: "hue-1", across: 30, down: 24 },
  { name: "Rebby", hue: "hue-6", across: 75, down: 60 },
  { name: "RUBBER!", hue: "hue-5", across: 35, down: 94 },
];
const nicknames = (names) => el("div", { class: "memorial__side" }, names.map(({ name, hue, across, down }) =>
  el("p", { class: `memorial__name ${hue}`, style: `--across: ${across}%; --down: ${down}%`, textContent: `"${name}"` })));

export function showMemorial() {
  titled("Rebel - Techtrash");
  const count = el("p", { class: "memorial__treats", role: "status" });
  const button = el("button", { class: "button", type: "button", textContent: LEAVE });
  const back = () => el("a", { href: to.home, textContent: "Return to Site" });
  document.getElementById("page").replaceChildren(el("section", { class: "memorial" },
    back(),
    el("h1", { class: "memorial__words", textContent: "Rest In Peace" }),
    el("div", { class: "memorial__around" },
      nicknames(LEFT),
      el("img", { class: "memorial__photo", src: "/img/rebel-photo.webp", alt: "Rebel in a gold party hat, smiling up at the camera", width: 750, height: 1104 }),
      nicknames(RIGHT)),
    el("h2", { class: "memorial__words", textContent: "Rebel" }),
    el("p", { class: "memorial__dates", textContent: "June 11th, 2007 - May 18th, 2025" }),
    count,
    button,
    back()));

  let left = null;    // the server's count, null until it answers
  let sending = 0;    // clicks it hasn't answered yet
  let complaining;    // timer, while the button shows an error
  const show = () => { count.textContent = left === null ? "\u00a0" : plural(left + sending, "Treat"); };
  const heard = ({ treats }) => { left = Math.max(left ?? 0, treats); };   // answers can come out of order

  button.addEventListener("click", async () => {
    if (complaining) return;
    sending += 1;   // counts right away, the answer corrects it
    show();
    try {
      heard(await api(TREATS, { method: "POST" }));
    } catch (error) {
      button.textContent = error.message;
      clearTimeout(complaining);
      complaining = setTimeout(() => {
        complaining = null;
        button.textContent = LEAVE;
      }, 4000);
    }
    sending -= 1;
    show();
  });

  show();
  api(TREATS).then(heard).then(show, () => {});
}
