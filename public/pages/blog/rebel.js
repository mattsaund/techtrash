// Rebel, my dog. Walks the headline panel's bottom edge, from the right side to
// the buttons and back, and stops to sit, lick a paw, sniff or bark.
// Clicking him opens his page (memorial.js). img/rebel.png holds his frames, facing
// right. Reduced motion leaves him sitting.

import { to } from "./site.js";
import { el, forNow } from "./util.js";

// Frame numbers in the sheet.
const WALK = [0, 1, 2, 3, 4, 5, 6, 7];
const STAND = 8;
const STAND_BLINK = 9;
const WAG = [10, 11];
const TURN = 12;
const FRONT = 13;
const HALF_SIT = 14;
const SIT = 15;
const SIT_BLINK = 16;
const SIT_WAG = 17;
const LOOK = 18;   // sitting, facing you
const LOOK_BLINK = 19;
const BARK = [20, 21, 22];        // gathers, barks, closes his mouth
const SNIFF = [23, 24, 25, 26];   // the first is halfway down
const LICK = [27, 28, 29];

const PER_ROW = 8;
const ROWS = 4;
const WIDE = 64;      // frame size, --site-rebel-w and -h in tokens.css
const TALL = 44;
const STRIDE = 3;     // px per walk frame, what his paws move, so they don't slide
const STRIDE_MS = 90;
const EDGE = 2;       // px of a frame's empty side that can hang over the strip's ends
const PLACE = "techtrash:rebel";

const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
const dog = el("canvas");
const pen = dog.getContext("2d");
const link = el("a", { class: "rebel__dog", href: to.rebel, "aria-label": "Rebel" }, dog);
link.draggable = false;   // or a click that moves along with him turns into a drag

let x = Infinity;   // px along the strip, draw() keeps it inside
let way = -1;       // 1 faces right, -1 left
let paces = 0;
let pose = STAND;   // the frame showing
let room = 0;       // the strip's width
let zoom;           // screen pixels per px
let sheet;          // the frames at that zoom

const rightEnd = () => Math.max(-EDGE, room - WIDE + EDGE);
const end = () => (way < 0 ? -EDGE : rightEnd());

// Resizes his frames to whole screen pixels, so he's sharp at any zoom.
// Not left to drawImage(), since Firefox blurs what it shrinks.
async function fit() {
  const now = devicePixelRatio;
  if (zoom === now) return;
  const wide = Math.round(WIDE * now);
  const tall = Math.round(TALL * now);
  sheet = await createImageBitmap(art, { resizeWidth: wide * PER_ROW, resizeHeight: tall * ROWS, resizeQuality: "pixelated" });
  zoom = now;
  dog.width = wide;
  dog.height = tall;
}

function draw() {
  // found every time, since an admin edit redraws the panel (frame.js)
  const strip = document.querySelector(".rebel");
  if (!strip) return;
  if (link.parentNode !== strip) strip.append(link);
  room = strip.clientWidth || room;   // 0 while the window is minimized
  x = Math.max(-EDGE, Math.min(x, rightEnd()));
  link.style.left = `${Math.round(x * zoom) / zoom}px`;
  const { width, height } = dog;
  pen.setTransform(way, 0, 0, 1, way < 0 ? width : 0, 0);
  pen.clearRect(0, 0, width, height);
  pen.drawImage(sheet, (pose % PER_ROW) * width, Math.floor(pose / PER_ROW) * height, width, height, 0, 0, width, height);
}

// The animation frame makes him wait while the tab is hidden.
async function show(frame, ms) {
  pose = frame;
  await fit();
  draw();
  await new Promise((done) => setTimeout(() => requestAnimationFrame(done), ms));
}
async function play(frames) {
  for (const [frame, ms] of frames) await show(frame, ms);
}
async function walkTo(goal) {
  while ((goal() - x) * way > 0) {
    x += way * Math.min(STRIDE, Math.abs(goal() - x));
    await show(WALK[paces++ % WALK.length], STRIDE_MS);
  }
}
async function turn() {
  await play([[STAND, 220], [TURN, 110], [FRONT, 140]]);
  way = -way;
  await play([[TURN, 110], [STAND, 180]]);
}

// Frames as [frame, ms], repeated a random number of times.
const times = (least, most, frames) => Array(least + Math.floor(Math.random() * (most - least + 1))).fill(frames).flat();
const seated = (...frames) => [[STAND, 150], [HALF_SIT, 120], ...frames, [HALF_SIT, 120], [STAND, 250]];

const STOPS = [
  // sits and looks at you
  () => seated([SIT, 900], [LOOK, 1500], [LOOK_BLINK, 130], [LOOK, 1300], [SIT, 600], [SIT_BLINK, 130], [SIT, 500]),
  // barks
  () => [[STAND, 350], ...times(2, 3, [[BARK[0], 100], [BARK[1], 130], [BARK[2], 70]]), [STAND, 500]],
  // sits and wags
  () => seated([SIT, 700], [SIT_BLINK, 130], [SIT, 400], ...times(4, 7, [[SIT_WAG, 170], [SIT, 170]]), [SIT, 700]),
  // licks a paw
  () => seated([SIT, 500], ...times(5, 8, [[LICK[0], 170], [LICK[1], 120], [LICK[2], 200], [LICK[1], 120]]), [SIT, 800]),
  // sniffs the ground
  () => [[STAND, 200], [SNIFF[0], 140], ...times(3, 5, [[SNIFF[1], 300], [SNIFF[2], 170], [SNIFF[1], 220], [SNIFF[3], 190]]), [SNIFF[0], 140], [STAND, 350]],
  // stands and wags
  () => [[STAND, 400], [STAND_BLINK, 130], [STAND, 300], ...times(3, 5, [[WAG[0], 140], [STAND, 90], [WAG[1], 140], [STAND, 90]]), [STAND, 400]],
];
let last;
function stop() {
  const others = STOPS.filter((one) => one !== last);   // never the same twice running
  last = others[Math.floor(Math.random() * others.length)];
  return play(last());
}

async function live() {
  if (still) for (;;) await show(SIT, 1000);
  await show(STAND, 400);
  for (;;) {
    const spot = x + (end() - x) * (0.2 + Math.random() * 0.6);
    await walkTo(() => (way < 0 ? Math.max(spot, end()) : Math.min(spot, end())));
    await stop();
    await walkTo(end);
    if (Math.random() < 0.5) await stop();
    await turn();
  }
}

// Every link is a page load, so he picks up where he was.
const was = forNow.get(PLACE);
if (was) {
  x = was.x ?? x;   // Infinity is saved as null
  way = was.way;
}
addEventListener("pagehide", () => forNow.set(PLACE, { x, way }));

// browsers keep /img/ for a week, no-cache checks for a newer picture first
const picture = fetch("/img/rebel.png", { cache: "no-cache" }).then((response) => response.blob());
if (!window.pageDrawn) await new Promise((drawn) => addEventListener("pagedrawn", drawn, { once: true }));
const art = await picture;
await fit();
addEventListener("resize", draw);   // keeps him inside when the window shrinks
if (document.querySelector(".rebel")) live();   // his own page has no panel to walk on
