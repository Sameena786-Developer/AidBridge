// Start the FastAPI backend from the backend/venv with the right Python path.
import { spawn } from "node:child_process";
import { copyFileSync, existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const backend = path.join(root, "backend");
const python = process.platform === "win32"
  ? path.join(backend, "venv", "Scripts", "python.exe")
  : path.join(backend, "venv", "bin", "python");

if (!existsSync(python)) {
  console.error("Backend venv not found. Run start-aidbridge.bat or start-aidbridge.ps1 once to create it.");
  process.exit(1);
}
// Create backend/.env from the example on first run. Never overwrite saved keys.
const envFile = path.join(backend, ".env");
if (!existsSync(envFile)) {
  copyFileSync(path.join(backend, ".env.example"), envFile);
  console.log("Created backend/.env from backend/.env.example - add your API keys there.");
}

const child = spawn(python, ["-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"], {
  cwd: backend,
  stdio: "inherit",
});
child.on("exit", (code) => process.exit(code ?? 0));
