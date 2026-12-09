// Bundles the extension into dist/ (load it unpacked from there).
import { build } from "esbuild";
import { cpSync, mkdirSync, rmSync } from "node:fs";

rmSync("dist", { recursive: true, force: true });
mkdirSync("dist");
await build({
  entryPoints: { content: "src/content.ts", background: "src/background.ts", sidepanel: "src/sidepanel.ts" },
  bundle: true, format: "iife", target: "chrome116", outdir: "dist", logLevel: "warning",
});
for (const file of ["manifest.json", "src/sidepanel.html", "src/sidepanel.css"]) cpSync(file, `dist/${file.split("/").pop()}`);
cpSync("icons", "dist/icons", { recursive: true });
if (process.argv.includes("--test")) {
  mkdirSync(".test-bundle", { recursive: true });
  await build({ entryPoints: ["tests/react-select-harness.jsx"], bundle: true, format: "iife", target: "chrome116",
    outfile: ".test-bundle/react-select.js", logLevel: "warning" });
}
console.log("built dist/");
