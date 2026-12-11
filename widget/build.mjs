// Builds the minified widget the server sends: backend/src/saathi/static/widget.min.js.
// The banner records a hash of the source, so the server (and a test) can tell when the
// minified file is out of date. Run with: npm run build
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { transformSync } from "esbuild";

const dir = new URL("../backend/src/saathi/static/", import.meta.url);
const src = readFileSync(new URL("widget.js", dir), "utf8");
const hash = createHash("sha256").update(src).digest("hex");
const { code } = transformSync(src, { minify: true, target: "es2018", legalComments: "none" });
const out = `/*! AU Saathi widget | source sha256:${hash} */\n${code}`;
writeFileSync(new URL("widget.min.js", dir), out);
console.log(`widget.min.js: ${Buffer.byteLength(src)} -> ${Buffer.byteLength(out)} bytes`);
