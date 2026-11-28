// Isolated, reusable Chrome process lifecycle: locate an executable, launch
// it against a fresh temporary profile with remote debugging on an
// OS-assigned port, and dispose its owned group and profile.

import { spawn } from "node:child_process";
import { constants } from "node:fs";
import { mkdtemp, readFile, rm, stat } from "node:fs/promises";
import { setTimeout as sleep } from "node:timers/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { CleanupError, InfraError } from "./reasons.mjs";
import { acquireStartupSlot } from "./startup-coordinator.mjs";

const CANDIDATE_PATHS = [
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/Applications/Chromium.app/Contents/MacOS/Chromium",
  "/usr/bin/google-chrome",
  "/usr/bin/google-chrome-stable",
  "/usr/bin/chromium",
  "/usr/bin/chromium-browser",
];

async function pathIsExecutable(path) {
  try {
    const { access, constants } = await import("node:fs/promises");
    await access(path, constants.X_OK);
    return true;
  } catch {
    return false;
  }
}

/** Resolve a Chrome executable. Never downloads or installs one. */
export async function resolveChromeExecutable(explicitPath) {
  const candidates = [];
  if (explicitPath) candidates.push(explicitPath);
  if (process.env.PRESENTATION_HARNESS_CHROME) {
    candidates.push(process.env.PRESENTATION_HARNESS_CHROME);
  }
  candidates.push(...CANDIDATE_PATHS);
  for (const candidate of candidates) {
    if (await pathIsExecutable(candidate)) return candidate;
  }
  throw new InfraError(
    "chrome-not-found",
    "no installed Chrome executable found; pass --chrome <path> or set PRESENTATION_HARNESS_CHROME",
  );
}

// Chrome leads an owned process group. Disposal covers helpers that inherit it,
// including renderers, GPU processes and zygotes. On Linux the Crashpad handler
// starts in its own session, outside the owned group.
export const GROUP_TERM_GRACE_MS = 3000;
export const GROUP_KILL_WAIT_MS = 2000;
export const PROFILE_REMOVE_ATTEMPTS = 20;
export const PROFILE_REMOVE_DELAY_MS = 100;
const RETRYABLE_REMOVE_CODES = new Set(["ENOTEMPTY", "EBUSY", "EPERM", "EACCES", "EMFILE", "ENFILE"]);

const ownedGroups = new Set();
let exitHooksInstalled = false;

function signalGroup(pgid, signal) {
  try { process.kill(-pgid, signal); } catch { /* group already gone */ }
}
function groupAlive(pgid) {
  try { process.kill(-pgid, 0); return true; }
  catch (error) { return error.code === "EPERM"; }
}
async function waitForGroupGone(pgid, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (groupAlive(pgid)) {
    if (Date.now() >= deadline) return false;
    await sleep(25);
  }
  return true;
}
// End any still-owned Chrome group on observer exit. These groups are
// separate from the observer's own process group.
function installExitHooks() {
  if (exitHooksInstalled) return;
  exitHooksInstalled = true;
  const killAll = () => { for (const pgid of ownedGroups) signalGroup(pgid, "SIGKILL"); };
  process.once("exit", killAll);
  for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"]) {
    // A process that already handles the signal (an entry point or the correction
    // owner) does its own cleanup and exits, which runs the exit hook above.
    // Taking the signal over would pre-empt that cleanup.
    if (process.listenerCount(signal) > 0) continue;
    const onSignal = () => {
      // Only a process with no other handler dies here.
      process.removeListener(signal, onSignal);
      if (process.listenerCount(signal) > 0) return;
      killAll();
      process.kill(process.pid, signal);
    };
    process.on(signal, onSignal);
  }
}
const IO_CUTOFF = Symbol("Chrome I/O cutoff");

async function untilIOCutoff(pending, deadline, signal) {
  let timer;
  let stop;
  const cutoff = new Promise((resolve) => {
    stop = () => resolve(IO_CUTOFF);
    timer = setTimeout(stop, Math.max(0, Math.ceil(deadline - performance.now())));
  });
  signal?.addEventListener("abort", stop, { once: true });
  if (signal?.aborted) stop();
  try {
    return await Promise.race([cutoff, pending]);
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", stop);
  }
}

async function removeProfile(profileDir) {
  const removal = new AbortController();
  const { signal } = removal;
  const deadline = performance.now() + PROFILE_REMOVE_ATTEMPTS * PROFILE_REMOVE_DELAY_MS;
  let lastError;
  const pending = (async () => {
    for (let attempt = 0; attempt < PROFILE_REMOVE_ATTEMPTS; attempt += 1) {
      signal.throwIfAborted();
      try { await rm(profileDir, { recursive: true, force: true }); return; }
      catch (error) {
        lastError = error;
        if (!RETRYABLE_REMOVE_CODES.has(error.code) || attempt + 1 === PROFILE_REMOVE_ATTEMPTS) throw error;
        await sleep(PROFILE_REMOVE_DELAY_MS, undefined, { signal });
      }
    }
  })();
  try {
    const result = await untilIOCutoff(pending, deadline);
    if (result === IO_CUTOFF) {
      const error = new Error("Chrome profile removal timed out", { cause: lastError });
      error.code = lastError?.code ?? "ETIMEDOUT";
      throw error;
    }
  } finally {
    removal.abort();
  }
}

// Active launch allowance (after the startup slot is held). Measured cold first
// launches reached 11.2 s in CI. The Python owner (tests/helpers/
// correction_browser_owner.py) waits 240 s, above queue + allowance + observer
// grace = 120 + 45 + 60 s; a test keeps the two languages equal. Tests inject a
// shorter `launchTimeoutMs` instead of waiting this long.
export const CHROME_LAUNCH_TIMEOUT_MS = 45000;
export const SLOT_QUEUE_TIMEOUT_MS = 120000;
// A launch ready past this mark but inside the allowance is reported on stderr.
export const SLOW_LAUNCH_MS = 10000;
// Test-only override (DEMO_CHROME_LAUNCH_TIMEOUT_MS), else the allowance.
export function resolveLaunchTimeoutMs(env = process.env) {
  const value = Number.parseInt(env.DEMO_CHROME_LAUNCH_TIMEOUT_MS ?? "", 10);
  return Number.isInteger(value) && value > 0 ? value : CHROME_LAUNCH_TIMEOUT_MS;
}
// The allowance launchChromeOwned applies when the caller passes none.
export function launchTimeoutFor(options = {}) {
  return options.launchTimeoutMs ?? resolveLaunchTimeoutMs();
}

async function inspectDevToolsFile(filePath, observer, signal) {
  let metadata = null;
  try {
    const contents = await readFile(filePath, {
      encoding: "utf8", flag: constants.O_RDONLY | constants.O_NONBLOCK, signal,
    });
    if (observer) {
      try {
        const info = await stat(filePath);
        metadata = { size: info.size, mtime_wall_ms: info.mtimeMs };
      } catch { /* unavailable */ }
    }
    const [portLine, pathLine] = contents.split("\n");
    // Readiness needs a complete line of decimal digits.
    const port = Number.parseInt(portLine, 10);
    if (contents.includes("\n") && /^[0-9]+$/.test(portLine) && Number.isInteger(port) && port > 0) {
      return { fileState: "ready", metadata, result: { port, browserPath: pathLine.trim() } };
    }
    return { fileState: "malformed", metadata };
  } catch (error) {
    const code = ["EACCES", "EPERM", "EISDIR", "EIO"].includes(error.code) ? error.code : "other";
    return { fileState: error.code === "ENOENT" ? "missing" : `unreadable:${code}`, metadata };
  }
}

async function waitForDevToolsActivePort(profileDir, timeoutMs, state, observer, slowMs = SLOW_LAUNCH_MS) {
  const startedAt = performance.now();
  const filePath = join(profileDir, "DevToolsActivePort");
  const deadline = startedAt + timeoutMs;
  const reading = new AbortController();
  let pending;
  let originalError = null;
  let graceDeadline = null;
  try {
    for (;;) {
      if (state.cancelled()) {
        if (observer) await observer.finish("cancelled", false, state.details()).catch(() => {});
        throw originalError || new InfraError("chrome-launch-failed", "Chrome launch cancelled");
      }
      const failure = state.failure();
      if (failure) {
        if (observer) await observer.finish(originalError ? "exit_after_deadline" : "exit_before_ready", false, state.details()).catch(() => {});
        throw originalError || new InfraError("chrome-launch-failed", failure);
      }
      // Reuse any in-flight read that spans the diagnostic grace window.
      pending ??= inspectDevToolsFile(filePath, observer, reading.signal);
      const sample = await untilIOCutoff(pending, graceDeadline ?? deadline, state.signal);
      if (state.signal.aborted) continue;
      if (sample !== IO_CUTOFF) {
        pending = undefined;
        if (observer) await observer.observe(sample.fileState, state.pid(), true, sample.metadata).catch(() => {});
      }
      const now = performance.now();
      if (!originalError && (sample === IO_CUTOFF || now >= deadline)) {
        if (observer) { try { observer.deadline(); } catch { /* diagnostic only */ } }
        originalError = new InfraError("chrome-launch-failed", `Chrome stayed alive without DevToolsActivePort before the launch timeout; ${state.diagnostics()}`);
        if (!observer) throw originalError;
        graceDeadline = deadline + observer.graceMs;
      }
      const result = sample === IO_CUTOFF ? null : sample.result;
      if (result && !originalError) {
        const took = Math.round(now - startedAt);
        if (took > slowMs) process.stderr.write(`slow Chrome launch: ${took} ms\n`);
        if (observer) await observer.finish("ready_accepted", true, state.details()).catch(() => {});
        return result;
      }
      if (result) {
        await observer.finish("ready_after_deadline", true, state.details()).catch(() => {});
        throw originalError;
      }
      if (originalError && now >= graceDeadline) {
        await observer.finish("not_ready_after_grace", false, state.details()).catch(() => {});
        throw originalError;
      }
      if (!pending) await sleep(Math.min(25, Math.max(0, (graceDeadline ?? deadline) - performance.now())));
    }
  } finally {
    reading.abort();
  }
}

/**
 * Launch one isolated Chrome process with a fresh temporary profile.
 * Returns a handle with { wsUrl, process, dispose() }.
 */
async function launchChromeOwned(explicitPath, options = {}) {
  const {
    onOwnership = null, observer = null, slowLaunchMs = SLOW_LAUNCH_MS,
    cancelled = () => false, beforeProfileRemoval,
  } = options;
  const launchTimeoutMs = launchTimeoutFor(options);
  let executable;
  try { executable = await resolveChromeExecutable(explicitPath); }
  catch (error) { if (observer) await observer.finish("resolve_failure", false, { exit_kind: "resolve_error", stderr_bytes: 0 }).catch(() => {}); throw error; }
  const profileDir = await mkdtemp(join(tmpdir(), "presentation-harness-profile-"));

  const args = [
    "--headless=new",
    "--disable-gpu",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-sync",
    "--disable-translate",
    "--mute-audio",
    `--user-data-dir=${profileDir}`,
    "--remote-debugging-port=0",
    "about:blank",
  ];
  if (typeof process.getuid === "function" && process.getuid() === 0) {
    args.unshift("--no-sandbox");
  }

  let child = null;
  let exited = false;
  let exitInfo = null;
  let disposePromise = null;
  const readiness = new AbortController();
  let spawnError = null;
  // Drain stderr continuously, retaining only fixed diagnostic categories. Never
  // emit raw browser output, paths or data; memory stays bounded under a flood.
  let stderrTail = "";
  let stderrBytes = 0;
  const categories = new Set();
  // Only fixed phrases are emitted; unknown output is represented by its
  // byte count. This prevents paths, URLs and arbitrary stderr entering logs.
  const patterns = [
    ["devtools-active-port-write-error", /Error writing DevTools active port to file/],
    ["devtools-http-server-start-error", /Cannot start http server for devtools\./],
    ["pthread-create-resource-unavailable", /pthread_create[^\n]{0,120}resource temporarily unavailable/i],
    ["thread-start-resource-unavailable", /(?:failed to start|start_thread)[^\n]{0,120}resource temporarily unavailable/i],
    ["cannot-allocate-memory", /cannot allocate memory/i],
    ["out-of-memory", /out of memory/i],
    ["too-many-open-files", /too many open files/i],
    ["no-usable-sandbox", /no usable sandbox/i],
    ["running-as-root-without-no-sandbox", /running as root without --no-sandbox/i],
    ["failed-to-move-to-new-namespace", /failed to move to new namespace/i],
    ["user-namespace-operation-not-permitted", /(?:user namespace|unshare)[^\n]{0,120}operation not permitted/i],
    ["profile-in-use", /(?:profile|user data directory)[^\n]{0,120}(?:already in use|appears to be in use)/i],
    ["singleton-lock-failed", /failed to create[^\n]{0,120}singletonlock/i],
    ["devtools-bind-address-in-use", /(?:bind|address)[^\n]{0,120}address already in use/i],
    ["missing-x-server", /missing x server or \$display/i],
    ["crashpad-handler-failed", /crashpad[^\n]{0,120}(?:failed|error)/i],
    ["zygote-fork-failed", /(?:fork|zygote)[^\n]{0,120}(?:failed|resource temporarily unavailable)/i],
  ];
  function captureStderr(chunk) {
    stderrBytes = Math.min(Number.MAX_SAFE_INTEGER, stderrBytes + chunk.length);
    const text = stderrTail + chunk.toString("utf8");
    if (observer && /DevTools listening on\s/i.test(text)) { try { observer.advertised(); } catch { /* diagnostic only */ } }
    for (const [name, pattern] of patterns) if (pattern.test(text)) { categories.add(name); if (observer) { try { observer.recognize(name); } catch { /* diagnostic only */ } } }
    stderrTail = text.slice(-256);
  }
  const diagnostics = () => `stderr_bytes=${stderrBytes}; stderr_categories=${[...categories].sort().join(",") || "none"}`;
  const state = {
    signal: readiness.signal,
    cancelled: () => Boolean(disposePromise),
    pid: () => child?.pid || null,
    details: () => ({ stderr_bytes: stderrBytes,
      exit_kind: spawnError ? "spawn_error" : exited ? "exited" : "alive",
      exit_code: Number.isInteger(exitInfo?.code) ? exitInfo.code : null,
      exit_signal: ["SIGTERM", "SIGKILL", "SIGABRT", "SIGSEGV", "SIGTRAP", "SIGILL", "SIGBUS"].includes(exitInfo?.signal) ? exitInfo.signal : null,
      spawn_code: ["ENOENT", "EACCES", "ENOEXEC", "ENOMEM", "EMFILE", "ENFILE", "EAGAIN"].includes(spawnError) ? spawnError : null }),
    diagnostics,
    failure: () => spawnError ? `Chrome spawn failed (code=${spawnError}); ${diagnostics()}` :
      exited ? `Chrome exited before readiness (code=${exitInfo.code}, signal=${exitInfo.signal}); ${diagnostics()}` : null,
  };

  function dispose() {
    if (disposePromise) return disposePromise;
    readiness.abort();
    disposePromise = (async () => {
      const failures = [];
      if (child?.pid) {
        const pgid = child.pid;
        // Ask the whole group to stop, then insist; helpers outlive the main
        // process, so the main process exiting is not evidence the group is gone.
        signalGroup(pgid, "SIGTERM");
        let gone = await waitForGroupGone(pgid, GROUP_TERM_GRACE_MS);
        if (!gone) {
          signalGroup(pgid, "SIGKILL");
          gone = await waitForGroupGone(pgid, GROUP_KILL_WAIT_MS);
        }
        if (gone) ownedGroups.delete(pgid);
        else failures.push(new CleanupError("chrome-group", "chrome-process-group-survived"));
      }
      // An owned stream must not keep the event loop alive after disposal.
      try { child?.stderr?.destroy(); } catch { /* already closed */ }
      try {
        await beforeProfileRemoval?.();
      } catch (error) {
        failures.push(error);
      }
      try {
        await removeProfile(profileDir);
      } catch (error) {
        failures.push(new CleanupError("chrome-profile", "Chrome profile removal failed", error));
      }
      throwFailures(failures);
    })();
    return disposePromise;
  }

  async function failLaunch(error) {
    const failures = [error];
    try { await dispose(); } catch (cleanupError) { failures.push(cleanupError); }
    throwFailures(failures);
  }

  // The profile is owned before spawn, and the child is covered immediately
  // after it exists. The runner can therefore clean both while the launch
  // handshake is still waiting for DevToolsActivePort.
  try {
    if (onOwnership) onOwnership(dispose);
  } catch (error) {
    return failLaunch(error);
  }
  if (disposePromise || cancelled()) {
    if (observer) await observer.finish("cancelled", false, state.details()).catch(() => {});
    return failLaunch(new InfraError("chrome-launch-failed", "Chrome launch cancelled"));
  }

  try {
    // detached: the child leads its own process group (pgid === pid).
    child = spawn(executable, args, { stdio: ["ignore", "ignore", "pipe"], detached: true });
    if (child.pid) { ownedGroups.add(child.pid); installExitHooks(); }
  } catch (error) {
    if (observer) await observer.finish("spawn_failure", false, { stderr_bytes: 0, exit_kind: "spawn_error", spawn_code: ["ENOENT", "EACCES", "ENOEXEC", "ENOMEM", "EMFILE", "ENFILE", "EAGAIN"].includes(error.code) ? error.code : null }).catch(() => {});
    return failLaunch(new InfraError("chrome-launch-failed", `failed to spawn Chrome (code=${error.code || "unknown"})`));
  }

  child.stderr.on("data", captureStderr);
  child.once("error", (error) => {
    spawnError = error.code || "unknown";
    exited = true;
    readiness.abort();
  });
  child.once("exit", (code, signal) => {
    exited = true;
    exitInfo = { code, signal };
    readiness.abort();
    // A group that ended on its own is no longer ours; its id may be reused.
    if (!groupAlive(child.pid)) ownedGroups.delete(child.pid);
  });

  let devtools;
  try {
    devtools = await waitForDevToolsActivePort(profileDir, launchTimeoutMs, state, observer, slowLaunchMs);
  } catch (error) {
    return failLaunch(error);
  }

  if (exited || disposePromise) {
    return failLaunch(new InfraError(
      "chrome-launch-failed",
      `Chrome exited during launch (code=${exitInfo?.code}, signal=${exitInfo?.signal})`,
    ));
  }

  const wsUrl = `ws://127.0.0.1:${devtools.port}${devtools.browserPath}`;

  return {
    wsUrl,
    pid: child.pid,
    onExit(handler) {
      child.on("exit", handler);
    },
    isExited() {
      return exited;
    },
    dispose,
  };
}

function throwFailures(failures) {
  if (failures.length === 1) throw failures[0];
  if (failures.length > 1) {
    const error = new AggregateError(failures, failures[0].message);
    error.reasonCode = "browser-cleanup-failed";
    throw error;
  }
}

// No gate is installed for standalone callers. Queue time is outside the
// existing active launch timeout. On failure the slot covers group shutdown;
// removing the profile can proceed after the slot is released.
export async function launchChrome(explicitPath, options = {}) {
  const root = process.env.DEMO_CHROME_STARTUP_DIR;
  if (!root) return launchChromeOwned(explicitPath, options);
  let cancelled = false;
  let disposeOwned = null;
  if (options.onOwnership) options.onOwnership(async () => {
    cancelled = true;
    if (disposeOwned) await disposeOwned();
  });
  const queueStarted = performance.now();
  let slot;
  try { slot = await acquireStartupSlot(root, { cancelled: () => cancelled, timeoutMs: options.queueTimeoutMs ?? SLOT_QUEUE_TIMEOUT_MS }); }
  catch (error) {
    if (options.observer) await options.observer.finish("queue_failed", false, {
      queue_ms: Math.round(performance.now() - queueStarted), exit_kind: "queue_error", stderr_bytes: 0,
    }).catch(() => {});
    throw error;
  }
  if (options.observer) { try { options.observer.beginActive(slot.queueMs); } catch { /* diagnostic only */ } }
  let slotRelease;
  const releaseSlot = () => slotRelease ??= slot.release().catch(
    (error) => new CleanupError("chrome-startup-slot", "Chrome startup queue release failed", error),
  );
  let chrome = null;
  const failures = [];
  try {
    if (cancelled) throw new InfraError("chrome-launch-failed", "Chrome startup queue cancelled");
    chrome = await launchChromeOwned(explicitPath, {
      ...options,
      cancelled: () => cancelled,
      onOwnership(dispose) { disposeOwned = dispose; },
      async beforeProfileRemoval() {
        await Promise.all([releaseSlot(), options.beforeProfileRemoval?.()]);
      },
    });
  } catch (error) { failures.push(error); }
  const slotFailure = await releaseSlot();
  if (slotFailure) {
    failures.push(slotFailure);
    if (chrome) {
      try { await chrome.dispose(); } catch (cleanupError) { failures.push(cleanupError); }
    }
  }
  throwFailures(failures);
  return chrome;
}
