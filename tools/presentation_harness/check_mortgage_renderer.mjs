import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../../packages/presentation/pages/citation-walk.v1.html", import.meta.url), "utf8");
function functionText(name, nextMarker) {
  const start = html.indexOf(`function ${name}(`);
  const end = html.indexOf(nextMarker, start);
  assert(start >= 0 && end > start, `could not locate ${name}`);
  return html.slice(start, end);
}

const code = functionText("validateMortgageBorrowingExplanation", "\ndocument.addEventListener");
class SectionError extends Error {}
function el(tag, attributes, children) {
  return { tag, attributes: attributes || {}, children: [...(children || [])], appendChild(child) { this.children.push(child); } };
}
const context = { SectionError, el, Set, Number, String, Object, Array };
vm.runInNewContext(code, context);
const render = context.renderMortgageBorrowingExplanation;
const base = {
  schema: "mortgage-borrowing-explanation.v5", reports: [], groups: [], orphanRelationships: [],
  line8aDispositions: [{ artifact_id: "tax.us.2025.rule.f1098-line8a", disposition: "blocked" }],
  line8aFindings: [],
  calculationChain: { publications: [], dispositions: [], resolvedContent: [] },
};
const blocked = el("root", null, []);
render(blocked, base);
assert.match(JSON.stringify(blocked), /amount unavailable/);
assert.doesNotMatch(JSON.stringify(blocked), /group amount: 0/);

const actualZero = structuredClone(base);
actualZero.line8aDispositions[0] = {
  artifact_id: "tax.us.2025.rule.f1098-line8a", disposition: "published", finding_id: "demo.line8a.zero",
};
actualZero.line8aFindings = [{ id: "demo.line8a.zero", symbol: "tax.us.2025.schedule-a.line8a", value: 0, pins: [] }];
const published = el("root", null, []);
render(published, actualZero);
assert.match(JSON.stringify(published), /group amount: 0/);

const missingPeer = structuredClone(base);
missingPeer.schema = "mortgage-borrowing-explanation.v5";
missingPeer.reports = [{
  payer: "demo.lender", statement: "demo.statement", taxYear: "2025",
  statementLabel: { lender: "Demo lender", statement: "Demo statement", taxYear: "2025" },
  reportedInterest: { findingId: "demo.box1", value: 22000 }, boxObservations: [],
  reasonChain: null, localAnswers: [], relationships: [],
  paymentComparisons: [{
    findingId: "demo.comparison", value: "different-payments", title: "All payments are separate",
    peer: null, peerIdentityStatus: "unavailable", applicability: "unresolved-applicability",
    supportFindingIds: [],
    explanation: "This recorded comparison cannot be used because the peer report identity is unavailable.",
  }],
}];
const missingPeerRoot = el("root", null, []);
render(missingPeerRoot, missingPeer);
assert.match(JSON.stringify(missingPeerRoot), /peer report identity unavailable/);
assert.doesNotMatch(JSON.stringify(missingPeerRoot), /undefined/);

const earlier = structuredClone(base);
earlier.schema = "mortgage-borrowing-explanation.v4";
assert.throws(() => render(el("root", null, []), earlier), SectionError);

const malformed = structuredClone(base);
malformed.line8aDispositions = [{ artifact_id: "tax.us.2025.rule.f1098-line8a", disposition: "published" }];
assert.throws(() => render(el("root", null, []), malformed), SectionError);
console.log("mortgage renderer runtime checks passed: blocked, actual zero, missing peer, earlier version, malformed correspondence");
