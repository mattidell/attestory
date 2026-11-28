// Observe the runner's real resources and inject cleanup conditions on demand.
import childProcess from "node:child_process";
import fs, { writeFileSync } from "node:fs";
import { syncBuiltinESMExports } from "node:module";
import { Server } from "node:net";
import { basename, join } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

const state = process.env.DEMO_RUNNER_STATE;
const mark = (name, value = "") => writeFileSync(join(state, name), value);
const ioError = () => Object.assign(new Error("demo I/O failure"), { code: "EIO" });
const spawn = childProcess.spawn;
childProcess.spawn = (...args) => {
  const child = spawn(...args);
  if (child.pid) writeFileSync(join(state, "chrome.pid"), String(child.pid));
  return child;
};

const remove = fs.promises.rm;
fs.promises.rm = async (path, options) => {
  if (process.env.DEMO_RUNNER_STALL_DISPOSAL === "1" &&
      basename(path).startsWith("presentation-harness-profile-")) {
    mark("profile-removing");
    await new Promise(() => {});
  }
  if (process.env.DEMO_RUNNER_DISPOSE_FAILURE === "1" &&
      basename(path).startsWith("presentation-harness-profile-")) {
    mark("dispose-failed");
    throw ioError();
  }
  if (basename(path) === "chrome-startup-slot") {
    mark("slot-releasing");
    await sleep(750);
    if (process.env.DEMO_RUNNER_SLOT_FAILURE === "1") throw ioError();
  }
  return remove(path, options);
};
const makeTemp = fs.promises.mkdtemp;
fs.promises.mkdtemp = async (prefix, options) => {
  if (process.env.DEMO_RUNNER_HOLD_PROFILE === "1") {
    mark("profile-creating");
    await sleep(750);
  }
  return makeTemp(prefix, options);
};
const read = fs.promises.readFile;
fs.promises.readFile = async (path, ...args) => {
  if (process.env.DEMO_RUNNER_STALL_READ === "1" && basename(path) === "DevToolsActivePort") {
    mark("port-reading");
    await new Promise(() => {});
  }
  return read(path, ...args);
};
const write = fs.promises.writeFile;
fs.promises.writeFile = async (path, ...args) => {
  if (basename(path) === "demo-observation.json") {
    mark("observation-writing");
    if (process.env.DEMO_RUNNER_HOLD_WRITE === "1") await new Promise(() => {});
    if (process.env.DEMO_RUNNER_WRITE_FAILURE === "1") throw ioError();
  }
  return write(path, ...args);
};
syncBuiltinESMExports();

if (process.env.DEMO_RUNNER_WATCH_STDOUT === "1") {
  const stdoutWrite = process.stdout.write.bind(process.stdout);
  process.stdout.write = (text, callback) => stdoutWrite(text, (error) => {
    callback?.(error);
    if (error?.code === "EPIPE") mark("stdout-epipe");
  });
}

if (process.env.DEMO_RUNNER_OPEN_CONNECTION === "1") {
  const listen = Server.prototype.listen;
  Server.prototype.listen = function (...args) {
    this.once("listening", () => mark("server-port", String(this.address().port)));
    this.once("connection", () => mark("server-connected"));
    return listen.apply(this, args);
  };
}

const close = Server.prototype.close;
Server.prototype.close = function (callback) {
  return close.call(this, (error) => {
    if (!error) writeFileSync(join(state, "server-closed"), "");
    callback?.(process.env.DEMO_RUNNER_SERVER_FAILURE === "1" ? ioError() : error);
  });
};

// A stray resource must not decide when the runner exits.
if (process.env.DEMO_RUNNER_LEAK === "1") setTimeout(() => {}, 30_000);
