// Exit 1 if two files differ (used by `npm run check:api`).
import { readFileSync, rmSync } from "node:fs";
const [a, b] = process.argv.slice(2);
const same = readFileSync(a, "utf8") === readFileSync(b, "utf8");
rmSync(b, { force: true });
if (!same) {
  console.error(`${a} is out of date. Run: npm run gen:api`);
  process.exit(1);
}
console.log("API types are up to date.");
