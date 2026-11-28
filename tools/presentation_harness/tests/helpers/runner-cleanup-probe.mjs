// Inject a profile removal failure while observing the real server close.
import fs, { writeFileSync } from "node:fs";
import { syncBuiltinESMExports } from "node:module";
import { Server } from "node:net";
import { basename, join } from "node:path";

const state = process.env.DEMO_RUNNER_STATE;
const remove = fs.promises.rm;
fs.promises.rm = async (path, options) => {
  if (basename(path).startsWith("presentation-harness-profile-")) {
    writeFileSync(join(state, "dispose-failed"), "");
    throw Object.assign(new Error("demo profile removal failure"), { code: "EIO" });
  }
  return remove(path, options);
};
syncBuiltinESMExports();

const close = Server.prototype.close;
Server.prototype.close = function (callback) {
  return close.call(this, (error) => {
    if (!error) writeFileSync(join(state, "server-closed"), "");
    callback(error);
  });
};

// A stray resource must not decide when the runner exits.
if (process.env.DEMO_RUNNER_LEAK === "1") setTimeout(() => {}, 30_000);
