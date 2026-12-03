// Assemble a self-contained portable folder and archive it.
// Layout: skillget(.exe) + resources/{node(.exe), server/, frontend/}
// Windows -> .zip via PowerShell; macOS/Linux -> .tar.gz via tar.
import fs from "node:fs/promises";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..");
const RELEASE = path.join(ROOT, "src-tauri", "target", "release");
const RESOURCES = path.join(ROOT, "src-tauri", "resources");
const OUT = path.join(ROOT, "src-tauri", "target", "portable");
const STAGE = path.join(OUT, "skillget");
const version = JSON.parse(await fs.readFile(path.join(ROOT, "package.json"), "utf8")).version;
const isWin = process.platform === "win32";
const isMac = process.platform === "darwin";
const osTag = isWin ? "windows" : isMac ? `macos-${process.arch}` : "linux";
const bin = isWin ? "skillget.exe" : "skillget";
const archive = isWin
  ? path.join(OUT, `skillget-${version}-windows-portable.zip`)
  : path.join(OUT, `skillget-${version}-${osTag}-portable.tar.gz`);

await fs.rm(OUT, { recursive: true, force: true });
await fs.mkdir(STAGE, { recursive: true });
await fs.copyFile(path.join(RELEASE, bin), path.join(STAGE, bin));
if (!isWin) {
  await fs.chmod(path.join(STAGE, bin), 0o755);
}
await fs.cp(RESOURCES, path.join(STAGE, "resources"), { recursive: true });

const result = isWin
  ? spawnSync("powershell", ["-NoProfile", "-Command",
      `Compress-Archive -Path '${STAGE}' -DestinationPath '${archive}' -CompressionLevel Optimal -Force`],
    { stdio: "inherit" })
  : spawnSync("tar", ["-czf", archive, "-C", OUT, "skillget"], { stdio: "inherit" });
if (result.status !== 0) process.exit(result.status ?? 1);

const stat = await fs.stat(archive);
console.log(`portable archive: ${archive} (${(stat.size / 1024 / 1024).toFixed(1)} MB)`);
// Remove the staging dir so release-upload globs only match the archive.
await fs.rm(STAGE, { recursive: true, force: true });
