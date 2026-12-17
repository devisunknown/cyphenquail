/**
 * Generates the Cyphenquial app icon (1024×1024 PNG) with no image tooling.
 * Run `node scripts/make-icon.mjs`, then `npx tauri icon app-icon.png`.
 */
import { deflateSync } from "node:zlib";
import { writeFileSync } from "node:fs";

const SIZE = 1024;
const pixels = Buffer.alloc(SIZE * SIZE * 4);

const clamp01 = (value) => Math.min(1, Math.max(0, value));

function mix(a, b, t) {
  return a + (b - a) * t;
}

function gradientColor(t) {
  const stops = [
    [0, [176, 190, 255]],
    [0.45, [190, 168, 247]],
    [0.75, [238, 177, 231]],
    [1, [255, 193, 211]],
  ];
  for (let index = 0; index < stops.length - 1; index += 1) {
    const [start, from] = stops[index];
    const [end, to] = stops[index + 1];
    if (t <= end) {
      const local = (t - start) / (end - start);
      return from.map((channel, channelIndex) =>
        Math.round(mix(channel, to[channelIndex], clamp01(local))),
      );
    }
  }
  return stops[stops.length - 1][1];
}

function roundedRectCoverage(x, y, inset, radius) {
  const half = SIZE / 2 - inset;
  const qx = Math.abs(x - SIZE / 2) - (half - radius);
  const qy = Math.abs(y - SIZE / 2) - (half - radius);
  const distance =
    Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) +
    Math.min(Math.max(qx, qy), 0) -
    radius;
  return clamp01(0.5 - distance);
}

function cMarkCoverage(x, y) {
  const dx = x - SIZE / 2;
  const dy = y - SIZE / 2;
  const distanceFromRing = Math.abs(Math.hypot(dx, dy) - 258) - 64;
  const angle = Math.atan2(dy, dx);
  if (Math.abs(angle) < 0.88) return 0;
  return clamp01(0.5 - distanceFromRing);
}

for (let y = 0; y < SIZE; y += 1) {
  for (let x = 0; x < SIZE; x += 1) {
    const offset = (y * SIZE + x) * 4;
    const shape = roundedRectCoverage(x, y, 70, 232);
    if (shape <= 0) {
      pixels[offset + 3] = 0;
      continue;
    }

    const t = clamp01((x * 0.55 + y * 0.45) / SIZE);
    const [r, g, b] = gradientColor(t);

    // Soft top-left gloss.
    const gloss = clamp01(
      1 - Math.hypot(x - SIZE * 0.32, y - SIZE * 0.24) / (SIZE * 0.55),
    );

    const mark = cMarkCoverage(x, y);

    const baseR = Math.min(255, r + gloss * 46);
    const baseG = Math.min(255, g + gloss * 46);
    const baseB = Math.min(255, b + gloss * 46);

    const inkR = 38;
    const inkG = 36;
    const inkB = 46;

    pixels[offset] = Math.round(mix(baseR, inkR, mark));
    pixels[offset + 1] = Math.round(mix(baseG, inkG, mark));
    pixels[offset + 2] = Math.round(mix(baseB, inkB, mark));
    pixels[offset + 3] = Math.round(shape * 255);
  }
}

/* Minimal PNG encoder. */
const crcTable = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k += 1) {
    c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  }
  return c >>> 0;
});

function crc32(buffer) {
  let crc = 0xffffffff;
  for (const byte of buffer) {
    crc = crcTable[(crc ^ byte) & 0xff] ^ (crc >>> 8);
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function chunk(type, data) {
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length);
  const typeAndData = Buffer.concat([Buffer.from(type, "ascii"), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(typeAndData));
  return Buffer.concat([length, typeAndData, crc]);
}

const header = Buffer.alloc(13);
header.writeUInt32BE(SIZE, 0);
header.writeUInt32BE(SIZE, 4);
header[8] = 8;
header[9] = 6;
header[10] = 0;
header[11] = 0;
header[12] = 0;

const raw = Buffer.alloc((SIZE * 4 + 1) * SIZE);
for (let y = 0; y < SIZE; y += 1) {
  raw[y * (SIZE * 4 + 1)] = 0;
  pixels.copy(raw, y * (SIZE * 4 + 1) + 1, y * SIZE * 4, (y + 1) * SIZE * 4);
}

const png = Buffer.concat([
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
  chunk("IHDR", header),
  chunk("IDAT", deflateSync(raw, { level: 9 })),
  chunk("IEND", Buffer.alloc(0)),
]);

writeFileSync(new URL("../app-icon.png", import.meta.url), png);
console.log("Wrote app-icon.png (1024×1024)");
