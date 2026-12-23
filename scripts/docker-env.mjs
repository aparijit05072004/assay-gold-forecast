// Writes .env for docker compose with random secrets. Never overwrites an existing file.
import { randomBytes } from "node:crypto";
import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const path = join(dirname(fileURLToPath(import.meta.url)), "..", ".env");
const secret = (n) => randomBytes(n).toString("hex"); // hex is safe inside a database URL
try {
  writeFileSync(path, `POSTGRES_PASSWORD=${secret(24)}\nJWT_SECRET=${secret(32)}\nADMIN_TOKEN=${secret(32)}\n`, { flag: "wx", mode: 0o600 });
  console.log("Wrote .env with new random secrets. Keep it private.");
} catch (e) {
  if (e.code !== "EEXIST") throw e;
  console.log(".env already exists, leaving it alone.");
}
