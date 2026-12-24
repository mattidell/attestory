import { CDPClient } from "../../tools/presentation_harness/lib/cdp.mjs";
import { launchChrome } from "../../tools/presentation_harness/lib/chrome.mjs";
import { createObservation } from "../../tools/presentation_harness/lib/chrome-observation.mjs";

// Interaction mechanics of the correction page: a headless-Chrome client
// that drives the real served page and reads its DOM back. It makes no API
// call itself -- the page's own fetch calls do. The journeys run against a
// scripted session that serves synthetic, tax-free replies
// (tests/test_correction_page_mechanics.py); they read element visibility,
// outcome classes and control state, never tax text. Python counts the
// requests the page sent.

const pageUrl = process.argv[2];
const scenario = process.argv[3] || "confirmed";
if (!pageUrl) {
  process.stderr.write("correction-browser-probe-failed\n");
  process.exit(1);
}

let chrome;
let client;
let targetId;
let contextId;
const sharedEndpoint = process.env.DEMO_SHARED_CHROME_WS || null;

async function evaluate(expression, sessionId) {
  const result = await client.send(
    "Runtime.evaluate",
    { expression, awaitPromise: true, returnByValue: true },
    sessionId,
  );
  if (result.exceptionDetails) {
    throw new Error("browser-evaluation-failed: " + JSON.stringify(result.exceptionDetails));
  }
  return result.result.value;
}

// One step. A confirm, a retry, or the outcome read after a confirm runs a
// real recalculation; state and choose do not, but on a loaded CI runner
// both the confirmation panel and those HTTP calls also missed a short
// deadline. Every page-load event and every DOM wait uses this budget.
// The poll returns as soon as the condition is true. It does not sleep out
// the budget, and a missed condition fails once. Python's subprocess
// timeout counts these steps in _BROWSER_STEPS and must stay above the sum.
const WAIT_MS = 600_000;

async function waitUntil(expression, sessionId) {
  const deadline = Date.now() + WAIT_MS;
  while (Date.now() < deadline) {
    if (await evaluate(expression, sessionId)) return;
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  throw new Error("browser-state-timeout: " + expression);
}

async function clickNamedChoice(name, sessionId) {
  await waitUntil(`document.querySelector("#choice-list button") !== null`, sessionId);
  await evaluate(
    `(() => {
      const buttons = Array.from(document.querySelectorAll("#choice-list button"));
      const target = buttons.find((b) => b.textContent.includes(${JSON.stringify(name)}));
      if (!target) throw new Error("no-matching-choice");
      target.click();
      return true;
    })()`,
    sessionId,
  );
}

async function submitConfirmation(sessionId, response = "no") {
  await waitUntil(`document.getElementById("confirmation").hidden === false`, sessionId);
  const clueText = await evaluate(`document.getElementById("conf-clues").textContent`, sessionId);
  await evaluate(
    `(() => {
      document.getElementById("conf-response").value = ${JSON.stringify(response)};
      document.getElementById("confirm-btn").click();
      return true;
    })()`,
    sessionId,
  );
  return clueText;
}

async function choiceTexts(sessionId) {
  await waitUntil(
    `document.querySelector("#choice-list button") !== null ||
      document.getElementById("choice-list").textContent.includes("nothing to correct") ||
      document.getElementById("choice-list").textContent.includes("Nothing here to review")`,
    sessionId,
  );
  return evaluate(
    `Array.from(document.querySelectorAll("#choice-list button")).map((b) => b.textContent)`,
    sessionId,
  );
}

function outcomeState() {
  return `(() => {
    const outcome = document.getElementById("outcome");
    const retry = document.getElementById("retry-btn");
    const checkAgain = document.getElementById("check-again-btn");
    return {
      outcomeShown: outcome.hidden === false,
      outcomeClass: outcome.className,
      confirmationHidden: document.getElementById("confirmation").hidden === true,
      retryHidden: retry.hidden === true,
      checkAgainHidden: checkAgain === null || checkAgain.hidden === true,
      errorShown: document.getElementById("error").hidden === false,
    };
  })()`;
}

async function reloadPage(sessionId) {
  const loaded = client.waitFor("Page.loadEventFired", sessionId, WAIT_MS);
  await client.send("Page.reload", { ignoreCache: true }, sessionId);
  await loaded;
}

async function confirmNamedChoice(name, response, sessionId) {
  await clickNamedChoice(name, sessionId);
  await submitConfirmation(sessionId, response);
}

const OUTCOME_IS = (kind) => `document.getElementById("outcome").className.split(" ").includes(${JSON.stringify(kind)})`;

async function runConfirmed(sessionId) {
  // A refused choice shows an error and no further action; the other choice
  // shows its clue before it is chosen, opens the confirmation, and its
  // confirm shows the outcome. A reload shows the same outcome again.
  const buttons = await choiceTexts(sessionId);
  await clickNamedChoice("Demo item two", sessionId);
  await waitUntil(`document.getElementById("error").hidden === false`, sessionId);
  const refused = await evaluate(outcomeState(), sessionId);
  const clueText = await (async () => {
    await clickNamedChoice("Demo item one", sessionId);
    return submitConfirmation(sessionId, "no");
  })();
  await waitUntil(OUTCOME_IS("saved-and-calculated"), sessionId);
  const confirmed = await evaluate(outcomeState(), sessionId);
  await reloadPage(sessionId);
  await waitUntil(OUTCOME_IS("saved-and-calculated"), sessionId);
  const reloaded = await evaluate(outcomeState(), sessionId);
  return {
    complete: true,
    clueShownBeforeChoosing: buttons.some((text) => text.includes("Demo item one") && text.includes("demo clue")),
    refusalShowsError: refused.errorShown,
    refusalHidesConfirmation: refused.confirmationHidden,
    refusalHidesOutcome: !refused.outcomeShown,
    confirmationShowedClue: clueText.includes("demo clue"),
    confirmShowsOutcome: confirmed.outcomeShown && confirmed.confirmationHidden,
    confirmHidesRetry: confirmed.retryHidden,
    reloadShowsOutcome: reloaded.outcomeShown,
  };
}

async function runLostConfirm(sessionId) {
  // The confirm reply is lost after the session recorded the outcome. The
  // page recovers it by its token, shows it again after a reload, and never
  // confirms twice. A token this session never issued, planted before a
  // reload, leaves no outcome and no action, and is dropped.
  await confirmNamedChoice("Demo item one", "no", sessionId);
  await waitUntil(OUTCOME_IS("saved-and-calculated"), sessionId);
  const recovered = await evaluate(outcomeState(), sessionId);
  await reloadPage(sessionId);
  await waitUntil(OUTCOME_IS("saved-and-calculated"), sessionId);
  const reloaded = await evaluate(outcomeState(), sessionId);
  await evaluate(`sessionStorage.setItem("sli-correction-token", "demo-foreign-token")`, sessionId);
  await reloadPage(sessionId);
  await waitUntil(OUTCOME_IS("unknown"), sessionId);
  const foreign = await evaluate(outcomeState(), sessionId);
  const stored = await evaluate(`sessionStorage.getItem("sli-correction-token")`, sessionId);
  return {
    complete: true,
    recoveredOutcome: recovered.outcomeShown && recovered.retryHidden,
    reloadRecoveredOutcome: reloaded.outcomeShown,
    foreignTokenHidesActions: foreign.retryHidden && foreign.checkAgainHidden,
    foreignTokenDropped: stored === null,
  };
}

async function runRetry(sessionId) {
  // Saved but not calculated: the page offers "Calculate again"; one click
  // starts one request and the calculated outcome replaces the offer.
  await confirmNamedChoice("Demo item one", "no", sessionId);
  await waitUntil(OUTCOME_IS("saved-not-calculated"), sessionId);
  const offered = await evaluate(outcomeState(), sessionId);
  await evaluate(`document.getElementById("retry-btn").click()`, sessionId);
  await waitUntil(OUTCOME_IS("saved-and-calculated"), sessionId);
  const after = await evaluate(outcomeState(), sessionId);
  return {
    complete: true,
    retryOffered: offered.outcomeShown && !offered.retryHidden,
    retryReplacedByOutcome: after.outcomeShown && after.retryHidden,
  };
}

const REVIEW_CONTROLS_LOCKED = `["conf-response", "confirm-btn", "replace-btn"]
  .every((id) => document.getElementById(id).disabled)`;

async function runSupersede(sessionId) {
  // A confirm that would replace an earlier answer locks the review's
  // controls while in flight, then offers the replacement. Only that second
  // click shows an outcome.
  await clickNamedChoice("Demo item one", sessionId);
  await waitUntil(`document.getElementById("confirmation").hidden === false`, sessionId);
  const noticeWithQuestion = await evaluate(
    `document.getElementById("conf-replaces").hidden ? null : document.getElementById("conf-replaces-list").textContent`,
    sessionId,
  );
  const lockedInFlight = await evaluate(
    `(() => { document.getElementById("confirm-btn").click(); return ${REVIEW_CONTROLS_LOCKED}; })()`,
    sessionId,
  );
  await waitUntil(`document.getElementById("conf-earlier").hidden === false`, sessionId);
  const asked = await evaluate(outcomeState(), sessionId);
  const unlocked = await evaluate(`!(${REVIEW_CONTROLS_LOCKED})`, sessionId);
  await evaluate(`document.getElementById("replace-btn").click()`, sessionId);
  await waitUntil(OUTCOME_IS("saved-and-calculated"), sessionId);
  return { complete: true, noticeWithQuestion, lockedInFlight, askedWithoutOutcome: !asked.outcomeShown, unlockedToAnswer: unlocked };
}

async function runStale(sessionId) {
  // The first confirm is answered only after the person opens a second
  // review. Its reply leaves that review open, with no outcome.
  await confirmNamedChoice("Demo item one", "no", sessionId);
  await clickNamedChoice("Demo item one", sessionId);
  await waitUntil(
    `performance.getEntriesByType("resource").some((e) => e.name.endsWith("/api/confirm") && e.responseEnd > 0)`,
    sessionId,
  );
  const after = await evaluate(outcomeState(), sessionId);
  const locked = await evaluate(`document.getElementById("confirm-btn").disabled`, sessionId);
  return { complete: true, reviewStillOpen: !after.confirmationHidden, noOutcome: !after.outcomeShown,
    reviewUsable: !locked };
}

async function runRefusedWhileInFlight(sessionId) {
  // Choosing another answer that is refused, while a confirm is in flight,
  // leaves no locked confirmation behind.
  await confirmNamedChoice("Demo item one", "no", sessionId);
  await clickNamedChoice("Demo item two", sessionId);
  await waitUntil(`document.getElementById("error").hidden === false`, sessionId);
  const after = await evaluate(outcomeState(), sessionId);
  return { complete: true, noStrandedConfirmation: after.confirmationHidden };
}

const CALCULATE_VIEW = `(() => {
  const note = document.getElementById("calculate-note");
  return {
    openedShown: document.getElementById("opened").hidden === false,
    savedShown: document.getElementById("saved").hidden === false,
    noteShown: note.hidden === false,
    noteText: note.hidden ? "" : note.textContent,
    buttonEnabled: document.getElementById("calculate-btn").disabled === false,
    errorShown: document.getElementById("error").hidden === false,
    choicesShown: document.querySelector("#choice-list button") !== null,
  };
})()`;

async function runCalculate(sessionId) {
  // An opened account offers Calculate. The first answer is an explicit
  // "did not calculate": the page says so, keeps the account and offers
  // Calculate again. The second calculation's reply is lost: the page reads
  // the session state once and shows the calculated result with no failure
  // note. Waits: navigation, opened, note, result.
  await waitUntil(`document.getElementById("opened").hidden === false`, sessionId);
  await evaluate(`document.getElementById("calculate-btn").click()`, sessionId);
  await waitUntil(`document.getElementById("calculate-note").hidden === false`, sessionId);
  const refused = await evaluate(CALCULATE_VIEW, sessionId);
  await evaluate(`document.getElementById("calculate-btn").click()`, sessionId);
  await waitUntil(`document.getElementById("opened").hidden === true`, sessionId);
  const recovered = await evaluate(CALCULATE_VIEW, sessionId);
  return {
    complete: true,
    saysDidNotCalculate: refused.noteText === "This session did not calculate.",
    refusalKeepsAccount: refused.openedShown && !refused.savedShown,
    refusalOffersCalculateAgain: refused.buttonEnabled,
    lostReplyShowsResult: recovered.savedShown && recovered.choicesShown,
    lostReplyClaimsNoFailure: !recovered.noteShown && !recovered.errorShown,
  };
}

const SCENARIOS = {
  confirmed: runConfirmed,
  "lost-confirm": runLostConfirm,
  retry: runRetry,
  supersede: runSupersede,
  stale: runStale,
  "refused-in-flight": runRefusedWhileInFlight,
  calculate: runCalculate,
};

try {
  const run = SCENARIOS[scenario];
  if (!run) throw new Error("unknown-scenario: " + scenario);

  const observer = process.env.DEMO_CHROME_TRACE ? createObservation({
    label: scenario === "calculate" ? "correction-calculate-dropped" : "correction-other",
    output: process.env.DEMO_CHROME_TRACE,
  }) : null;
  if (!sharedEndpoint) chrome = await launchChrome(null, { observer });
  client = await CDPClient.connect(sharedEndpoint || chrome.wsUrl);
  if (sharedEndpoint) ({ browserContextId: contextId } = await client.send("Target.createBrowserContext", { disposeOnDetach: true }));
  ({ targetId } = await client.send("Target.createTarget", { url: "about:blank", ...(contextId ? { browserContextId: contextId } : {}) }));
  const { sessionId } = await client.send("Target.attachToTarget", { targetId, flatten: true });
  await client.send("Page.enable", {}, sessionId);
  await client.send("Runtime.enable", {}, sessionId);

  const loaded = client.waitFor("Page.loadEventFired", sessionId, WAIT_MS);
  await client.send("Page.navigate", { url: pageUrl }, sessionId);
  await loaded;

  const output = await run(sessionId);
  process.stdout.write(`${JSON.stringify(output)}\n`);
} catch (err) {
  process.stderr.write("correction-browser-probe-failed: " + String(err && err.message) + "\n");
  process.exitCode = 1;
} finally {
  if (client && targetId) {
    try {
      await client.send("Target.closeTarget", { targetId });
    } catch {
      // Cleanup continues through the owned browser process.
    }
  }
  if (client && contextId) {
    try { await client.send("Target.disposeBrowserContext", { browserContextId: contextId }); } catch { /* detached context is disposed by Chrome */ }
  }
  if (client && sharedEndpoint) client.close();
  if (client && !sharedEndpoint) {
    // Ask Chrome to exit on its own before the harness removes its
    // disposable profile. Under a loaded CI runner a signalled Chrome can
    // still be writing the profile when the removal starts (ENOTEMPTY).
    try {
      await Promise.race([
        client.send("Browser.close", {}),
        new Promise((resolve) => setTimeout(resolve, 10_000)),
      ]);
    } catch {
      // The connection closes as Chrome exits; disposal still runs below.
    }
    client.close();
  }
  if (chrome && !chrome.isExited()) {
    await new Promise((resolve) => {
      const timer = setTimeout(resolve, 30_000);
      chrome.onExit(() => {
        clearTimeout(timer);
        resolve();
      });
    });
  }
  if (chrome) await chrome.dispose();
}
