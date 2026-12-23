// Runs the FastAPI backend and the Next.js frontend together, with prefixed logs.
//   npm run dev        both
//   npm run dev:api    backend only
//   npm test           backend test suite
//   npm run reset      delete the local database + trained models
import { spawn, spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const backend = join(root, "backend");
const frontend = join(root, "frontend");
const win = process.platform === "win32";
const py = win ? join(backend, ".venv", "Scripts", "python.exe") : join(backend, ".venv", "bin", "python");
const mode = process.argv[2] || "all";

if (!existsSync(py)) {
  console.error("Backend virtualenv not found. Run  npm run setup  first.");
  process.exit(1);
}
if (mode === "test") process.exit(spawnSync(py, ["-m", "pytest", "-q"], { cwd: backend, stdio: "inherit" }).status ?? 1);
if (mode === "reset") process.exit(spawnSync(py, ["cli.py", "reset"], { cwd: backend, stdio: "inherit" }).status ?? 1);

const colors = { api: "\x1b[33m", web: "\x1b[36m" };
const procs = [];
function start(name, cmd, args, cwd) {
  const p = spawn(cmd, args, { cwd, shell: win && cmd === "npm", env: { ...process.env, FORCE_COLOR: "1" } });
  const tag = `${colors[name]}[${name}]\x1b[0m `;
  const pipe = (stream, out) => {
    let buf = "";
    stream.on("data", (d) => {
      buf += d.toString();
      const lines = buf.split(/\r?\n/);
      buf = lines.pop();
      for (const l of lines) out.write(tag + l + "\n");
    });
  };
  pipe(p.stdout, process.stdout);
  pipe(p.stderr, process.stderr);
  p.on("exit", (code) => {
    console.log(`${tag}exited with code ${code}`);
    procs.forEach((q) => q !== p && q.kill());
    process.exit(code ?? 0);
  });
  procs.push(p);
}

start("api", py, ["-m", "uvicorn", "app.main:app", "--reload", "--port", "8000", "--reload-dir", "app"], backend);
if (mode === "all") start("web", "npm", ["run", "dev"], frontend);
console.log("\n  API       http://localhost:8000/docs\n  Dashboard http://localhost:3000\n  First start trains the models (about a minute). Press Ctrl+C to stop.\n");
process.on("SIGINT", () => { procs.forEach((p) => p.kill()); process.exit(0); });
