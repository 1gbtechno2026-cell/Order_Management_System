/**
 * Runs backend (uvicorn, via the venv's own python) and frontend (vite) together.
 * Uses child_process.spawn with an explicit `cwd` per process instead of shell "cd X &&"
 * chains, which turned out to be unreliable on Windows (cmd.exe path-parsing quirks,
 * and orphaned processes when a wrapper shell exited but the child kept running).
 */
const { spawn } = require("child_process");
const path = require("path");

const root = __dirname;
const isWin = process.platform === "win32";

function run(name, command, args, cwd) {
  // npm's Windows shim is a .cmd, which Node can only launch through a shell; passing
  // the whole invocation as one string (rather than shell:true + an args array) avoids
  // Node's DEP0190 warning about unescaped concatenated args.
  const needsShell = isWin && command.endsWith(".cmd");
  const proc = needsShell
    ? spawn([command, ...args].join(" "), { cwd, shell: true })
    : spawn(command, args, { cwd });
  const prefix = `[${name}] `;
  proc.stdout.on("data", (d) => process.stdout.write(prefix + d));
  proc.stderr.on("data", (d) => process.stderr.write(prefix + d));
  proc.on("exit", (code) => console.log(`${prefix}exited with code ${code}`));
  return proc;
}

const backendPython = path.join(root, "backend", "venv", "Scripts", isWin ? "python.exe" : "python");
const backend = run(
  "backend",
  backendPython,
  ["-m", "uvicorn", "app.main:app", "--reload", "--host", "0.0.0.0", "--port", "8000"],
  path.join(root, "backend")
);

const frontend = run("frontend", isWin ? "npm.cmd" : "npm", ["run", "dev"], path.join(root, "frontend"));

let shuttingDown = false;
function shutdown() {
  if (shuttingDown) return;
  shuttingDown = true;
  backend.kill();
  frontend.kill();
  process.exit();
}
process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
