// Builds one self-contained review page for a store that serves single files
// (a stored page cannot load a second one): the UI mockup and the design doc
// go inside it.
//
//   node bundle.mjs <page>.html <out>.html [--ui <mockup>.html] [--doc <design>.md]
//
// Each goes in a text/plain script the page's renderer finds by id; "</script"
// is escaped so the content cannot end that element early.
import { readFileSync, writeFileSync } from "node:fs";

const [page, out, ...rest] = process.argv.slice(2);
const opts = {};
for (let i = 0; i < rest.length; i += 2) opts[rest[i]] = rest[i + 1];
if (!page || !out || Object.keys(opts).some((k) => !["--ui", "--doc"].includes(k) || !opts[k])) {
  console.error("usage: node bundle.mjs <page>.html <out>.html [--ui <mockup>.html] [--doc <design>.md]");
  process.exit(2);
}
const html = readFileSync(page, "utf8");
const at = html.lastIndexOf("</body>");
if (at < 0) {
  console.error(`${page}: no </body>`);
  process.exit(1);
}
const embed = (id, file) =>
  `<script type="text/plain" id="${id}">${readFileSync(file, "utf8").replace(/<\/script/gi, "<\\/script")}</script>\n`;
const blocks = (opts["--ui"] ? embed("ui-mockup", opts["--ui"]) : "") + (opts["--doc"] ? embed("design-doc", opts["--doc"]) : "");
const result = html.slice(0, at) + blocks + html.slice(at);
writeFileSync(out, result);
console.log(`${out}: ${Math.round(result.length / 1024)} KB${opts["--ui"] ? " · ui" : ""}${opts["--doc"] ? " · doc" : ""}`);
