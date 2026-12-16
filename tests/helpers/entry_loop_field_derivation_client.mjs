import { CDPClient } from "../../tools/presentation_harness/lib/cdp.mjs";
import { launchChrome } from "../../tools/presentation_harness/lib/chrome.mjs";

// Only the synthetic markers which the caller injected are observed.
const pageUrl = process.argv[2];
const expectPresentJson = process.argv[3];
if (!pageUrl || !expectPresentJson) {
  process.stderr.write("entry-field-derivation-probe-failed\n");
  process.exit(1);
}
const expectPresent = JSON.parse(expectPresentJson);

let chrome;
let client;
let targetId;

async function evaluate(expression, sessionId) {
  const result = await client.send(
    "Runtime.evaluate",
    { expression, awaitPromise: true, returnByValue: true },
    sessionId,
  );
  if (result.exceptionDetails) {
    throw new Error("browser-evaluation-failed");
  }
  return result.result.value;
}

async function waitUntil(expression, sessionId) {
  const deadline = Date.now() + 120_000;
  while (Date.now() < deadline) {
    if (await evaluate(expression, sessionId)) return;
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  throw new Error("browser-state-timeout");
}

try {
  chrome = await launchChrome(null);
  client = await CDPClient.connect(chrome.wsUrl);
  ({ targetId } = await client.send("Target.createTarget", { url: "about:blank" }));
  const { sessionId } = await client.send("Target.attachToTarget", {
    targetId,
    flatten: true,
  });
  await client.send("Page.enable", {}, sessionId);
  await client.send("Runtime.enable", {}, sessionId);

  const loaded = client.waitFor("Page.loadEventFired", sessionId, 60_000);
  await client.send("Page.navigate", { url: pageUrl }, sessionId);
  await loaded;
  await waitUntil(
    `document.querySelector("#w2-box1") !== null`,
    sessionId,
  );

  const bodyText = await evaluate("document.body.textContent", sessionId);
  const present = expectPresent.every((text) => bodyText.includes(text));

  process.stdout.write(`${JSON.stringify({ present })}\n`);
} catch {
  process.stderr.write("entry-field-derivation-probe-failed\n");
  process.exitCode = 1;
} finally {
  if (client && targetId) {
    try {
      await client.send("Target.closeTarget", { targetId });
    } catch {
      // Cleanup continues through the owned browser process.
    }
  }
  if (client) client.close();
  if (chrome) await chrome.dispose();
}
