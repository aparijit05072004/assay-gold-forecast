// Builds the static demo into frontend/out:  npm run demo:build
// Runs the real backend on synthetic data, exports its responses, then exports the website.
// Set NEXT_PUBLIC_BASE_PATH (for example /assay-gold-forecast) when it is served from a sub-path.
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const backend = join(root, "backend");
const frontend = join(root, "frontend");
const win = process.platform === "win32";
const venv = win ? join(backend, ".venv", "Scripts", "python.exe") : join(backend, ".venv", "bin", "python");
const python = existsSync(venv) ? venv : "python";

function run(cmd, args, cwd, env) {
  const r = spawnSync(cmd, args, { cwd, stdio: "inherit", shell: win && cmd === "npm", env: { ...process.env, ...env } });
  if (r.status !== 0) throw new Error(`Step failed: ${cmd} ${args.join(" ")}`);
}

// A throwaway database, so your own data is never read or changed.
const tmp = mkdtempSync(join(tmpdir(), "assay-demo-"));
try {
  run(python, ["cli.py", "export-demo", "--out", join(frontend, "public", "demo")], backend, {
    DATA_SOURCE: "synthetic", LIVE_MODE: "simulated", ENVIRONMENT: "development", REDIS_URL: "",
    DATABASE_URL: `sqlite:///${join(tmp, "demo.db").replaceAll("\\", "/")}`,
  });
  run("npm", ["run", "build"], frontend, { NEXT_PUBLIC_DEMO: "1" });
} finally {
  rmSync(tmp, { recursive: true, force: true });
  rmSync(join(frontend, "public", "demo"), { recursive: true, force: true });
}
console.log("\nStatic demo written to frontend/out");
