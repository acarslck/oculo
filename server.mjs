import { execFile } from "node:child_process";
import { createServer } from "node:http";
import { readFile, stat } from "node:fs/promises";
import { extname, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);
const rootDir = fileURLToPath(new URL(".", import.meta.url));
const distDir = resolve(rootDir, "dist");
const host = process.env.HOST || "localhost";
const port = Number(process.env.PORT || 3000);

async function ensureGitPull() {
  if (process.env.GIT_PULL_ON_START !== "true") return;
  try {
    const { stdout, stderr } = await execFileAsync("git", ["pull", "--ff-only"], { cwd: rootDir });
    if (stdout.trim()) console.log(`[git pull] ${stdout.trim()}`);
    if (stderr.trim()) console.warn(`[git pull] ${stderr.trim()}`);
  } catch (error) {
    console.warn(`[git pull] Failed, continuing with local files: ${error.message}`);
  }
}

async function ensureDependencies() {
  if (process.env.INSTALL_ON_START !== "true") return;
  try {
    await import("vite");
    return;
  } catch {
    // Missing dependency; install packages below.
  }

  console.log("[npm install] Installing missing dependencies...");
  const installEnv = { ...process.env, NODE_ENV: "development" };
  const cmd = process.platform === "win32" ? "cmd.exe" : "npm";
  const args =
    process.platform === "win32"
      ? ["/d", "/s", "/c", "npm", "install", "--include=dev", "--no-audit", "--no-fund"]
      : ["install", "--include=dev", "--no-audit", "--no-fund"];

  const { stdout, stderr } = await execFileAsync(cmd, args, {
    cwd: rootDir,
    env: installEnv
  });
  if (stdout.trim()) console.log(`[npm install] ${stdout.trim()}`);
  if (stderr.trim()) console.warn(`[npm install] ${stderr.trim()}`);
}

async function ensureBuild() {
  if (process.env.BUILD_ON_START !== "true") return;
  const { build } = await import("vite");
  await build({ configFile: resolve(rootDir, "vite.config.mjs") });
}

const contentTypes = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".ico": "image/x-icon",
  ".png": "image/png",
  ".svg": "image/svg+xml"
};

function safePath(urlPath) {
  let pathname;
  try {
    pathname = decodeURIComponent(new URL(urlPath, "http://localhost").pathname);
  } catch {
    return null;
  }

  if (pathname === "/privacy" || pathname === "/privacy/") pathname = "/privacy.html";
  if (pathname === "/terms" || pathname === "/terms/") pathname = "/terms.html";
  if (pathname === "/") pathname = "/index.html";

  const filePath = resolve(distDir, `.${pathname}`);
  if (filePath !== distDir && !filePath.startsWith(`${distDir}${sep}`)) return null;
  return filePath;
}

const server = createServer(async (request, response) => {
  const filePath = safePath(request.url || "/");
  if (!filePath) {
    response.writeHead(400).end("Bad Request");
    return;
  }

  try {
    let target = filePath;
    const fileStats = await stat(target).catch(() => null);
    if (!fileStats || !fileStats.isFile()) target = resolve(distDir, "index.html");

    const body = await readFile(target);
    response.writeHead(200, {
      "Content-Type": contentTypes[extname(target)] || "application/octet-stream",
      "Cache-Control": extname(target) === ".html" ? "no-cache" : "public, max-age=3600"
    });
    response.end(body);
  } catch {
    response.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
    response.end("Not Found");
  }
});

await ensureGitPull();
await ensureDependencies();
await ensureBuild();

server.listen(port, host, () => {
  console.log(`Oculo web listening at http://${host}:${port}`);
});
