import { existsSync, readFileSync, writeFileSync } from "node:fs";
import fs from "node:fs/promises";
import { syncBuiltinESMExports } from "node:module";
import { join } from "node:path";

export function alive(pid) {
  try { process.kill(pid, 0); return true; } catch (error) { return error.code === "EPERM"; }
}

export function observeProfileRemoval(stateDir) {
  const profilePath = join(stateDir, "profile.path");
  const originalRm = fs.rm;
  let observed = false;
  fs.rm = (path, options) => {
    // Sample at the first actual removal attempt, even if rm has to retry.
    if (!observed && existsSync(profilePath) && path === readFileSync(profilePath, "utf8")) {
      const pgid = Number(readFileSync(join(stateDir, "group.pid"), "utf8"));
      writeFileSync(join(stateDir, "group-at-removal"), alive(-pgid) ? "alive" : "ended");
      observed = true;
    }
    return originalRm(path, options);
  };
  syncBuiltinESMExports();
  return () => {
    fs.rm = originalRm;
    syncBuiltinESMExports();
  };
}

// The observer runs in a separate Node process and loads the probe with --import.
if (process.env.DEMO_PROFILE_REMOVAL_PROBE) {
  observeProfileRemoval(process.env.DEMO_PROFILE_REMOVAL_PROBE);
}
