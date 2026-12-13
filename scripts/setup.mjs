// One-time setup for AidBridge: env file, backend venv, dependencies.
// Safe to run again: it never overwrites backend/.env or an existing venv.
import { spawnSync } from "node:child_process";
import { copyFileSync, existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const backend = path.join(root, "backend");
const frontend = path.join(root, "frontend");
const isWin = process.platform === "win32";
const venv = path.join(backend, "venv");
const python = isWin ? path.join(venv, "Scripts", "python.exe") : path.join(venv, "bin", "python");

// Paths in this project can contain spaces, so quote every part of the command.
function quote(value) {
  return /[\s"]/.test(value) ? `"${value}"` : value;
}

function run(command, args, cwd) {
  const line = [command, ...args].map(quote).join(" ");
  const result = spawnSync(line, { cwd, stdio: "inherit", shell: true });
  if (result.error || result.status !== 0) {
    console.error(`[ERROR] ${line} failed in ${cwd}`);
    process.exit(result.status ?? 1);
  }
}

console.log("AidBridge setup");

// 1. backend/.env from the example. Never overwrite saved keys.
const envFile = path.join(backend, ".env");
if (existsSync(envFile)) {
  console.log("[1/5] backend/.env found - keeping your saved keys.");
} else {
  copyFileSync(path.join(backend, ".env.example"), envFile);
  console.log("[1/5] Created backend/.env from backend/.env.example.");
  console.log("      Add your API keys there when you have them.");
}

// 2. Backend virtual environment.
if (existsSync(python)) {
  console.log("[2/5] Backend venv found.");
} else {
  console.log("[2/5] Creating backend/venv ...");
  run("python", ["-m", "venv", venv], backend);
}

// 3. Backend packages.
console.log("[3/5] Installing backend packages ...");
run(python, ["-m", "pip", "install", "--disable-pip-version-check", "--quiet", "-r", "requirements.txt"], backend);

// 4. Frontend packages.
console.log("[4/5] Installing frontend packages ...");
run("npm", ["install", "--no-fund", "--no-audit"], frontend);

// 5. Database and OCR check. Safe to run again.
console.log("[5/5] Preparing the database ...");
run(python, [path.join(root, "scripts", "check-runtime.py")], root);

// Configuration status (prints booleans only, never keys).
console.log("\nChecking configuration ...");
run(python, [path.join(backend, "check_config.py")], root);

console.log("\nSetup done. Start both servers with:  npm run dev");
