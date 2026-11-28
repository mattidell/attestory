// Observe the runner's real resources and inject cleanup conditions on demand.
import childProcess from "node:child_process";
import fs, { writeFileSync } from "node:fs";
import { syncBuiltinESMExports } from "node:module";
import { Server } from "node:net";
import { basename, join } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

const state = process.env.DEMO_RUNNER_STATE;
const spawn = childProcess.spawn;
childProcess.spawn = (...args) => {
  const child = spawn(...args);
  if (child.pid) writeFileSync(join(state, "chrome.pid"), String(child.pid));
  return child;
};

const remove = fs.promises.rm;
fs.promises.rm = async (path, options) => {
  if (process.env.DEMO_RUNNER_DISPOSE_FAILURE === "1" &&
      basename(path).startsWith("presentation-harness-profile-")) {
    writeFileSync(join(state, "dispose-failed"), "");
    throw Object.assign(new Error("demo profile removal failure"), { code: "EIO" });
  }
  if (basename(path) === "chrome-startup-slot") await sleep(750);
  return remove(path, options);
};
syncBuiltinESMExports();

const close = Server.prototype.close;
Server.prototype.close = function (callback) {
  return close.call(this, (error) => {
    if (!error) writeFileSync(join(state, "server-closed"), "");
    callback?.(error);
  });
};

// A stray resource must not decide when the runner exits.
if (process.env.DEMO_RUNNER_LEAK === "1") setTimeout(() => {}, 30_000);
