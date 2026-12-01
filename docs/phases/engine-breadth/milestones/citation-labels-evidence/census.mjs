import { readFileSync } from "node:fs";
import vm from "node:vm";
import readline from "node:readline";

class FakeClassList {
  constructor(el) {
    this._el = el;
  }
  _tokens() {
    const raw = this._el.attributes.class || "";
    return raw ? raw.split(/\s+/).filter(Boolean) : [];
  }
  add(...names) {
    const set = new Set(this._tokens());
    for (const n of names) set.add(n);
    this._el.attributes.class = [...set].join(" ");
  }
  contains(name) {
    return this._tokens().includes(name);
  }
}

class FakeElement {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.attributes = {};
    this.children = [];
    this.listeners = {};
    this.classList = new FakeClassList(this);
    this.dataset = {};
  }
  get id() {
    return this.attributes.id || "";
  }
  set id(v) {
    this.attributes.id = String(v);
  }
  get hidden() {
    return Object.prototype.hasOwnProperty.call(this.attributes, "hidden");
  }
  set hidden(v) {
    if (v) this.attributes.hidden = "";
    else delete this.attributes.hidden;
  }
  get open() {
    return Object.prototype.hasOwnProperty.call(this.attributes, "open");
  }
  set open(v) {
    if (v) this.attributes.open = "";
    else delete this.attributes.open;
  }
  setAttribute(k, v) {
    this.attributes[k] = String(v);
    if (k.startsWith("data-")) {
      const camel = k.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      this.dataset[camel] = String(v);
    }
  }
  getAttribute(k) {
    return Object.prototype.hasOwnProperty.call(this.attributes, k) ? this.attributes[k] : null;
  }
  appendChild(child) {
    this.children.push(child);
    return child;
  }
  addEventListener(type, fn) {
    (this.listeners[type] ||= []).push(fn);
  }
  dispatchEvent(evt) {
    for (const fn of this.listeners[evt.type] || []) fn(evt);
  }
  click() {
    this.dispatchEvent({ type: "click", target: this });
  }
  focus() {}
  scrollIntoView() {}
}

class FakeText {
  constructor(text) {
    this.textContent = String(text);
  }
}

function walkElements(root, fn) {
  fn(root);
  for (const child of root.children || []) {
    if (child instanceof FakeElement) walkElements(child, fn);
  }
}

function collectVisibleText(node) {
  if (node instanceof FakeText) return [node.textContent];
  if (!(node instanceof FakeElement)) return [];
  if (node.hidden) return [];
  const out = [];
  for (const child of node.children) out.push(...collectVisibleText(child));
  return out;
}

function extractScript(html) {
  const m = html.match(/<script>([\s\S]*?)<\/script>/);
  if (!m) throw new Error("No <script> block found in page HTML");
  return m[1];
}

function renderButtons(pageHtml, modelObj) {
  const scriptSrc = extractScript(pageHtml).replace(
    "const MODEL = Object.freeze(__MODEL_JSON__);",
    "const MODEL = Object.freeze(__INJECTED_MODEL__);",
  );
  const rootIds = [
    "question-groups-root",
    "sections-root",
    "mortgage-explanation-root",
    "attachment-status-root",
    "citation-groups-root",
    "diagnostics-root",
  ];
  const mainEl = new FakeElement("main");
  const byId = new Map();
  for (const id of rootIds) {
    const div = new FakeElement("div");
    div.id = id;
    mainEl.appendChild(div);
    byId.set(id, div);
  }
  const registerIds = (node) => {
    if (node instanceof FakeElement) {
      if (node.id) byId.set(node.id, node);
      for (const c of node.children) registerIds(c);
    }
  };
  const document = {
    createElement(tag) {
      return new FakeElement(tag);
    },
    createTextNode(text) {
      return new FakeText(text);
    },
    getElementById(id) {
      registerIds(mainEl);
      return byId.get(id) || null;
    },
    addEventListener() {},
  };
  vm.runInNewContext(scriptSrc, {
    __INJECTED_MODEL__: modelObj,
    document,
    Set,
    Map,
    Number,
    String,
    Object,
    Array,
    JSON,
    Error,
    RegExp,
    Boolean,
  });
  const buttons = [];
  walkElements(mainEl, (el) => {
    if (el.tagName !== "BUTTON" || !el.classList.contains("citation")) return;
    buttons.push({
      siteId: el.id,
      pinId: el.attributes["data-pin-id"] || "",
      pinVersion: el.attributes["data-pin-version"] || "",
      title: el.attributes.title || "",
      label: collectVisibleText(el).join("").trim(),
    });
  });
  return buttons;
}

const pagePath = process.argv[2];
if (!pagePath) {
  process.stderr.write("usage: node census.mjs <citation-walk.html>\n");
  process.exit(2);
}
const pageHtml = readFileSync(pagePath, "utf8");
const rl = readline.createInterface({ input: process.stdin });
for await (const line of rl) {
  if (!line.trim()) continue;
  const rec = JSON.parse(line);
  let buttons = [];
  let error = null;
  try {
    buttons = renderButtons(pageHtml, rec.model);
  } catch (err) {
    error = String(err && err.message ? err.message : err);
  }
  process.stdout.write(JSON.stringify({ key: rec.key, error, buttons }) + "\n");
}
