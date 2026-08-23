import assert from "node:assert/strict";
import test from "node:test";

import {
  buildQueryRequest,
  failurePresentation,
  responsePresentation,
} from "../../src/knowledge_service/demo_static/demo_contract.js";
import { renderMarkdown } from "../../src/knowledge_service/demo_static/demo_markdown.js";

class FakeElement {
  constructor({ checked = false, tagName = "div", value = "" } = {}) {
    this.checked = checked;
    this.children = [];
    this.className = "";
    this.dataset = {};
    this.disabled = false;
    this.hidden = false;
    this.listeners = new Map();
    this.open = false;
    this.textContent = tagName === "#text" ? value : "";
    this.tagName = tagName;
    this.value = value;
  }

  addEventListener(name, handler) {
    this.listeners.set(name, handler);
  }

  append(...children) {
    this.children.push(...children);
    this.textContent += children.map((child) => child.textContent).join("");
  }

  focus() {
    this.focused = true;
  }

  replaceChildren(...children) {
    this.children = children;
    this.textContent = children.map((child) => child.textContent).join("");
  }

  async submit() {
    await this.listeners.get("submit")({ preventDefault() {} });
  }
}

function fakeResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  };
}

function installDemoDom() {
  const elements = {
    "#query-form": new FakeElement(),
    "#question": new FakeElement(),
    "#question-error": new FakeElement(),
    "#search-mode": new FakeElement({ value: "semantic" }),
    "#include-answer": new FakeElement({ checked: true }),
    "#submit-button": new FakeElement(),
    "#status": new FakeElement(),
    "#answer-heading": new FakeElement(),
    "#answer": new FakeElement(),
    "#confidence": new FakeElement(),
    "#warnings": new FakeElement(),
    "#warning-list": new FakeElement(),
    "#evidence-panel": new FakeElement(),
    "#evidence-count": new FakeElement(),
    "#evidence-results": new FakeElement(),
    "#request-json": new FakeElement(),
    "#response-json": new FakeElement(),
  };
  Object.defineProperty(globalThis, "document", { configurable: true, value: {
    createElement: (tagName) => new FakeElement({ tagName }),
    createTextNode: (text) => new FakeElement({ tagName: "#text", value: text }),
    querySelector: (selector) => elements[selector] ?? null,
    querySelectorAll: () => [],
  } });
  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: { clipboard: { writeText: async () => {} } },
  });
  Object.defineProperty(globalThis, "window", { configurable: true, value: { setTimeout: () => {} } });
  return elements;
}

test("the answer renderer formats common Markdown but never interprets raw HTML", () => {
  const elements = installDemoDom();
  const answer = elements["#answer"];

  renderMarkdown(answer, "**Bold** and `code`\n\n1. first\n2. second\n\n<script>unsafe()</script>");

  assert.equal(answer.children[0].tagName, "p");
  assert.equal(answer.children[0].children.some((child) => child.tagName === "strong"), true);
  assert.equal(answer.children[1].tagName, "ol");
  assert.equal(answer.children[2].textContent, "<script>unsafe()</script>");
});

async function loadDemo(elements) {
  await import(`../../src/knowledge_service/demo_static/demo.js?test=${Math.random()}`);
  return elements["#query-form"];
}

test("the default browser request uses the existing PolicyCenter query contract", () => {
  assert.deepEqual(buildQueryRequest("What does genExternalSchemas do?", "semantic", true), {
    question: "What does genExternalSchemas do?",
    filters: { product: "PolicyCenter" },
    search_mode: "semantic",
    max_results: 8,
    include_answer: true,
    include_results: true,
  });
});

test("the browser request lets search mode and answer generation change", () => {
  const body = buildQueryRequest("Explain policies", "hybrid", false);

  assert.equal(body.search_mode, "hybrid");
  assert.equal(body.include_answer, false);
  assert.equal("version" in body.filters, false);
});

test("the response presentation distinguishes answer, retrieval-only, warning, and empty states", () => {
  const result = { chunk_id: "chunk-1", text: "Evidence" };

  assert.deepEqual(responsePresentation({ results: [result], warnings: [], answer: "Answer" }, true), {
    answer: "Answer",
    heading: "Generated answer",
    kind: "info",
    status: "Query completed.",
    results: [result],
    warnings: [],
  });
  assert.equal(
    responsePresentation({ results: [result], warnings: [], answer: null }, false).heading,
    "Retrieval complete",
  );
  assert.equal(
    responsePresentation({ results: [result], warnings: ["Answer synthesis failed."], answer: null }, true).heading,
    "Retrieval completed with warning",
  );
  const empty = responsePresentation({ results: [], warnings: [], answer: "No relevant documentation was found." }, true);
  assert.equal(empty.heading, "No matching evidence");
  assert.equal(empty.answer, "No relevant documentation was found.");
});

test("the response presentation distinguishes query validation and rate-limit failures", () => {
  assert.equal(failurePresentation(400, "Question too large").heading, "Question needs adjustment");
  assert.equal(failurePresentation(429, "Retry shortly").heading, "Query temporarily unavailable");
});

test("the actual browser form blocks blanks and sends its configured request", async () => {
  const elements = installDemoDom();
  const form = await loadDemo(elements);
  let calls = 0;
  globalThis.fetch = async (url, options) => {
    calls += 1;
    assert.equal(url, "/v1/knowledge/query");
    assert.deepEqual(JSON.parse(options.body), buildQueryRequest("Explain policies", "hybrid", true));
    return fakeResponse(200, {
      answer: "A cited answer.",
      confidence: "HIGH",
      results: [{ chunk_id: "chunk-1", text: "Evidence", score: 0.9, page: 1 }],
      warnings: [],
    });
  };

  await form.submit();
  assert.equal(calls, 0);
  assert.equal(elements["#question-error"].hidden, false);

  elements["#question"].value = "Explain policies";
  elements["#search-mode"].value = "hybrid";
  await form.submit();
  assert.equal(calls, 1);
  assert.equal(elements["#answer-heading"].textContent, "Generated answer");
  assert.equal(elements["#answer"].textContent, "A cited answer.");
  assert.equal(elements["#confidence"].textContent, "HIGH confidence");
});

test("the actual browser form renders retrieval-only, empty, warning, error, and network states", async () => {
  const elements = installDemoDom();
  const form = await loadDemo(elements);
  elements["#question"].value = "Explain policies";
  const result = { chunk_id: "chunk-1", text: "Evidence", score: 0.9, page: 1 };

  elements["#include-answer"].checked = false;
  globalThis.fetch = async () => fakeResponse(200, { answer: null, confidence: "MEDIUM", results: [result], warnings: [] });
  await form.submit();
  assert.equal(elements["#answer-heading"].textContent, "Retrieval complete");

  elements["#include-answer"].checked = true;
  globalThis.fetch = async () => fakeResponse(200, { answer: "No relevant documentation was found.", confidence: "LOW", results: [], warnings: [] });
  await form.submit();
  assert.equal(elements["#answer-heading"].textContent, "No matching evidence");

  globalThis.fetch = async () => fakeResponse(200, { answer: null, confidence: "MEDIUM", results: [result], warnings: ["Answer synthesis failed."] });
  await form.submit();
  assert.equal(elements["#answer-heading"].textContent, "Retrieval completed with warning");

  globalThis.fetch = async () => fakeResponse(400, { detail: "Question too large" });
  await form.submit();
  assert.equal(elements["#answer-heading"].textContent, "Question needs adjustment");

  globalThis.fetch = async () => fakeResponse(429, { detail: "Retry shortly" });
  await form.submit();
  assert.equal(elements["#answer-heading"].textContent, "Query temporarily unavailable");

  globalThis.fetch = async () => { throw new Error("offline"); };
  await form.submit();
  assert.equal(elements["#answer-heading"].textContent, "Network error");
});

test("the actual browser form disables controls while a request is in flight", async () => {
  const elements = installDemoDom();
  const form = await loadDemo(elements);
  elements["#question"].value = "Explain policies";
  let resolveResponse;
  globalThis.fetch = () => new Promise((resolve) => { resolveResponse = resolve; });

  const submitting = form.submit();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(elements["#submit-button"].disabled, true);
  assert.equal(elements["#question"].disabled, true);
  resolveResponse(fakeResponse(200, { answer: "Answer", confidence: "HIGH", results: [], warnings: [] }));
  await submitting;
  assert.equal(elements["#submit-button"].disabled, false);
  assert.equal(elements["#question"].disabled, false);
});
