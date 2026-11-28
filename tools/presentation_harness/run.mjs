#!/usr/bin/env node
// Presentation-evaluation harness command. See
// docs/presentation-economy/README.md for the full contract.
//
//   node tools/presentation_harness/run.mjs --manifest <repo-relative-path> \
//     [--chrome <path>] [--observation-out <path>]
//
// Exit status: 0 all criteria passed; 1 completed with a criterion failure;
// 2 the run could not produce trustworthy results (manifest, target,
// browser, server, load, injection, or internal failure).

import { readFile, writeFile, realpath } from "node:fs/promises";
import { constants } from "node:fs";
import { isAbsolute, relative, resolve, sep } from "node:path";
import { validateManifest } from "./lib/manifest.mjs";
import { startLoopbackServer } from "./lib/server.mjs";
import { launchChrome } from "./lib/chrome.mjs";
import { runMatrix } from "./lib/executor.mjs";
import { buildReport, serializeReport, exitCodeForReport } from "./lib/report.mjs";
import { buildObservation } from "./lib/observation.mjs";
import { CleanupError, InfraError, ManifestError, safeInfraMessage } from "./lib/reasons.mjs";

const OUTPUT_DRAIN_MS = 1000;
const interruption = new AbortController();
const interrupted = new Promise((resolve) => {
  interruption.signal.addEventListener("abort", () => resolve(), { once: true });
});
for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => interruption.abort());
}
for (const stream of [process.stdout, process.stderr]) {
  // A failed write also emits an error event after invoking its callback.
  stream.on("error", () => {});
}

function parseArgs(argv) {
  const args = { manifest: null, chrome: null, observationOut: null };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--manifest") {
      args.manifest = argv[(i += 1)];
    } else if (arg === "--chrome") {
      args.chrome = argv[(i += 1)];
    } else if (arg === "--observation-out") {
      args.observationOut = argv[(i += 1)];
    } else {
      throw new InfraError("manifest-invalid", `unrecognized argument: ${arg}`);
    }
  }
  if (!args.manifest) {
    throw new InfraError("manifest-invalid", "--manifest <repo-relative-path> is required");
  }
  return args;
}

function writeStream(stream, text) {
  return new Promise((resolve, reject) => {
    stream.write(text, (error) => error ? reject(error) : resolve());
  });
}

async function drainOutput(pending) {
  let timer;
  const deadline = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error("output drain timed out")), OUTPUT_DRAIN_MS);
  });
  try {
    return await Promise.race([pending, deadline]);
  } finally {
    clearTimeout(timer);
  }
}

function failureLeaves(error) {
  return error instanceof AggregateError ? error.errors.flatMap(failureLeaves) : [error];
}

function writeInfraErrors(errors) {
  const failures = [...new Set(errors.flatMap(failureLeaves))].map((error) => ({
    reason: error instanceof InfraError ? error.reasonCode : "internal-error",
    ...(error instanceof CleanupError ? { stage: error.stage } : {}),
    ...(error instanceof InfraError && error.output ? { output: error.output } : {}),
  }));
  const reason = failures.find((failure) => failure.stage)?.reason ?? failures[0].reason;
  const details = failures.length > 1 || failures[0].stage || failures[0].output ? { failures } : {};
  return writeStream(process.stderr,
    `${JSON.stringify({ error: true, reason, message: safeInfraMessage(reason), ...details }, null, 2)}\n`,
  );
}

function humanSummary(report) {
  return (
    `presentation-harness: ${report.counts.total} case(s) — ` +
    `${report.counts.pass} pass, ${report.counts.fail} fail, ${report.counts.error} error\n`
  );
}

async function evaluate(failures) {
  const args = parseArgs(process.argv.slice(2));
  const repoRoot = await realpath(process.cwd());
  const startedAt = Date.now();

  if (typeof args.manifest !== "string" || args.manifest.trim() === "") {
    throw new InfraError("manifest-invalid", "manifest argument is required");
  }

  if (isAbsolute(args.manifest) || /^[a-zA-Z]:[\\/]/.test(args.manifest) || /^(?:[a-zA-Z][a-zA-Z0-9+.-]*:\/\/|\\\\)/.test(args.manifest)) {
    throw new InfraError("manifest-invalid", "manifest must be repository-relative");
  }
  const lexicalSegments = args.manifest.split(/[\\/]+/);
  if (lexicalSegments.some((segment) => segment === "..")) {
    throw new InfraError("manifest-invalid", "manifest traversal rejected");
  }
  const lexicalName = lexicalSegments.filter((segment) => segment !== "." && segment !== "").join("/");
  if (!lexicalName) throw new InfraError("manifest-invalid", "manifest path is empty");

  let manifestPath;
  let manifestName;
  try {
    manifestPath = await realpath(resolve(repoRoot, lexicalName));
    const repoRelative = relative(repoRoot, manifestPath);
    if (repoRelative === "" || repoRelative === ".." || repoRelative.startsWith(`..${sep}`) || isAbsolute(repoRelative)) {
      throw new Error("manifest escapes repository");
    }
    manifestName = repoRelative.split(sep).join("/");
  } catch (error) {
    if (error instanceof InfraError) throw error;
    if (error?.code === "ENOENT" || error?.code === "ENOTDIR") {
      throw new InfraError("manifest-not-found", "manifest could not be resolved");
    }
    throw new InfraError("manifest-invalid", "manifest path is outside the repository");
  }

  let manifestRaw;
  try {
    manifestRaw = await readFile(manifestPath, "utf8");
  } catch {
    throw new InfraError("manifest-not-found", "manifest could not be read");
  }

  let manifestJson;
  try {
    manifestJson = JSON.parse(manifestRaw);
  } catch {
    throw new InfraError("manifest-invalid", "manifest JSON is invalid");
  }

  let manifest;
  try {
    manifest = validateManifest(manifestJson);
  } catch (error) {
    if (error instanceof ManifestError) {
      throw new InfraError("manifest-invalid", `${error.reasonCode}: ${error.message}`);
    }
    throw error;
  }

  const allowedPaths = new Set();
  for (const candidate of manifest.candidatesById.values()) allowedPaths.add(candidate.path);
  for (const fixture of manifest.fixturesById.values()) allowedPaths.add(fixture.path);

  let server;
  let chromeHandle;
  let launchCleanup;
  let disposal;
  let serverClose;
  const closeServer = () => serverClose ??= server?.close().catch((error) => {
    failures.push(new CleanupError("loopback-server", "loopback server close failed", error));
  });
  const cancelLaunch = () => {
    if (!chromeHandle && launchCleanup) disposal ??= Promise.allSettled([launchCleanup()]);
  };
  interruption.signal.addEventListener("abort", cancelLaunch, { once: true });

  try {
    server = await startLoopbackServer(repoRoot, allowedPaths);
    if (interruption.signal.aborted) return;

    chromeHandle = await launchChrome(args.chrome, {
      beforeProfileRemoval: closeServer,
      onOwnership(dispose) {
        launchCleanup = dispose;
        if (interruption.signal.aborted) cancelLaunch();
      },
    });
    if (interruption.signal.aborted) return;

    const results = await Promise.race([
      runMatrix(chromeHandle, manifest, server.origin),
      interrupted,
    ]);
    if (interruption.signal.aborted) return;
    const report = buildReport(manifestName, manifest, results);

    const wallSeconds = Math.max(0, Math.round((Date.now() - startedAt) / 1000));
    const criteriaCompleted = [...new Set(results.map((result) => result.criterionId))].sort();
    const observation = buildObservation({
      id: `harness-run-${manifest.id}-${startedAt}`,
      manifestId: manifest.id,
      manifestProvenancePath: manifestName,
      wallSeconds,
      sessionCount: manifest.matrixEntries.length,
      casesCompleted: results.length,
      criteriaCompleted,
      verdict: report.counts.error > 0 ? "error" : report.passed ? "pass" : "fail",
    });

    return { report, observation, observationOut: args.observationOut };
  } catch (error) {
    failures.push(error);
  } finally {
    interruption.signal.removeEventListener("abort", cancelLaunch);
    try {
      const dispose = chromeHandle?.dispose ?? launchCleanup;
      disposal ??= dispose && Promise.allSettled([dispose()]);
      if (disposal) {
        const [result] = await disposal;
        if (result.status === "rejected") failures.push(result.reason);
      }
    } finally {
      await closeServer();
    }
  }
}

async function writeResult({ report, observation, observationOut }, failures) {
  const json = `${JSON.stringify(observation, null, 2)}\n`;
  const recordWrite = (output, pending) => pending.catch((error) => {
    if (interruption.signal.aborted && error?.name === "AbortError") return;
    const failure = new InfraError("output-write-failed", "harness output write failed");
    failure.output = output;
    failures.push(failure);
  });
  const writes = [
    recordWrite("report", writeStream(process.stdout, serializeReport(report))),
    recordWrite("stderr", writeStream(process.stderr, humanSummary(report) + json)),
  ];
  if (observationOut) {
    // Opening a FIFO with no reader must not leave a blocking filesystem job.
    const flag = constants.O_WRONLY | constants.O_CREAT | constants.O_TRUNC | constants.O_NONBLOCK;
    writes.push(recordWrite("observation", writeFile(observationOut, json, { flag, signal: interruption.signal })));
  }
  await drainOutput(Promise.race([Promise.all(writes), interrupted]));
}

async function main() {
  const failures = [];
  const result = await evaluate(failures).catch((error) => { failures.push(error); });
  // Chrome and the server are closed before any report output can wait on I/O.
  if (result && !interruption.signal.aborted) {
    try { await writeResult(result, failures); }
    catch {
      if (!interruption.signal.aborted) {
        failures.push(new InfraError("output-write-failed", "harness output write failed"));
      }
    }
  }
  if (interruption.signal.aborted) failures.push(new InfraError("interrupted", "harness interrupted"));
  if (failures.length) {
    // A closed or unread diagnostic pipe cannot change the failure exit status.
    try { await drainOutput(writeInfraErrors(failures)); } catch { /* best effort */ }
    return 2;
  }
  return exitCodeForReport(result.report);
}

process.exit(await main());
