import { build } from "esbuild";
import { copyFile, mkdir, readdir } from "node:fs/promises";
import { fileURLToPath } from "node:url";

process.chdir(fileURLToPath(new URL("../", import.meta.url)));
await mkdir("dist", { recursive: true });
await build({
  entryPoints: {
    settings: "src-ui/settings.ts",
    overlay: "src-ui/overlay.ts",
    bridge: "src-bridge/init.ts"
  },
  bundle: true,
  format: "iife",
  outdir: "dist",
  target: "es2022",
  minify: true,
  legalComments: "eof"
});
for (const name of await readdir("src-ui")) {
  if (/\.(css|html)$/.test(name)) await copyFile("src-ui/" + name, "dist/" + name);
}
