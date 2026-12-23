// One-time setup: Python virtualenv + backend deps, frontend node_modules, env files.
// Works on Windows, macOS and Linux:  npm run setup
import { spawnSync } from "node:child_process";
import { copyFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const [major, minor] = process.versions.node.split(".").map(Number);
if (major < 20 || (major === 20 && minor < 9)) {
  console.error(`Node.js 20.9 or newer is required (you have ${process.versions.node}). Install the LTS from https://nodejs.org`);
  process.exit(1);
}

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const backend = join(root, "backend");
const frontend = join(root, "frontend");
const win = process.platform === "win32";

function run(cmd, args, cwd) {
  console.log(`\n> ${cmd} ${args.join(" ")}   (${cwd.replace(root, ".") || "."})`);
  const r = spawnSync(cmd, args, { cwd, stdio: "inherit", shell: win && cmd === "npm" });
  if (r.status !== 0) {
    console.error(`\nStep failed: ${cmd} ${args.join(" ")}`);
    process.exit(r.status ?? 1);
  }
}

function findPython() {
  const candidates = win ? ["py -3.12", "py -3.11", "py -3", "python"] : ["python3.12", "python3.11", "python3", "python"];
  for (const c of candidates) {
    const [cmd, ...args] = c.split(" ");
    const r = spawnSync(cmd, [...args, "-c", "import sys; print(sys.version_info[:2] >= (3, 10))"], { encoding: "utf8" });
    if (r.status === 0 && r.stdout.trim() === "True") return [cmd, args];
  }
  console.error("Python 3.10+ was not found. Install it from https://www.python.org/downloads/ and re-run npm run setup.");
  process.exit(1);
}

const venvPy = win ? join(backend, ".venv", "Scripts", "python.exe") : join(backend, ".venv", "bin", "python");
if (!existsSync(venvPy)) {
  const [py, pyArgs] = findPython();
  run(py, [...pyArgs, "-m", "venv", ".venv"], backend);
}
run(venvPy, ["-m", "pip", "install", "--upgrade", "pip"], backend);
run(venvPy, ["-m", "pip", "install", "-r", "requirements.txt"], backend);

if (!existsSync(join(backend, ".env"))) copyFileSync(join(backend, ".env.example"), join(backend, ".env"));
if (!existsSync(join(frontend, ".env.local"))) copyFileSync(join(frontend, ".env.local.example"), join(frontend, ".env.local"));

run("npm", ["install", "--no-fund", "--no-audit"], frontend);
console.log("\nSetup complete. Start everything with:  npm run dev\nThen open http://localhost:3000");
