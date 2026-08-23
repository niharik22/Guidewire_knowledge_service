import { buildQueryRequest, failurePresentation, responsePresentation } from "./demo_contract.js";
import { renderMarkdown } from "./demo_markdown.js";

const form = document.querySelector("#query-form");
const questionInput = document.querySelector("#question");
const questionError = document.querySelector("#question-error");
const searchModeInput = document.querySelector("#search-mode");
const includeAnswerInput = document.querySelector("#include-answer");
const submitButton = document.querySelector("#submit-button");
const status = document.querySelector("#status");
const answerHeading = document.querySelector("#answer-heading");
const answer = document.querySelector("#answer");
const confidence = document.querySelector("#confidence");
const warnings = document.querySelector("#warnings");
const warningList = document.querySelector("#warning-list");
const evidencePanel = document.querySelector("#evidence-panel");
const evidenceCount = document.querySelector("#evidence-count");
const evidenceResults = document.querySelector("#evidence-results");
const requestJson = document.querySelector("#request-json");
const responseJson = document.querySelector("#response-json");

function setStatus(message, kind = "info") {
  status.textContent = message;
  status.dataset.kind = kind;
  status.hidden = !message;
}

function formatJson(value) {
  return JSON.stringify(value, null, 2);
}

function setAnswer(value) {
  renderMarkdown(answer, value);
}

function setWarnings(messages) {
  warningList.replaceChildren();
  for (const message of messages) {
    const item = document.createElement("li");
    item.textContent = message;
    warningList.append(item);
  }
  warnings.hidden = messages.length === 0;
}

function setEvidence(results) {
  evidenceResults.replaceChildren();
  evidencePanel.open = false;
  evidencePanel.hidden = results.length === 0;
  evidenceCount.textContent = results.length ? `(${results.length})` : "";

  for (const result of results) {
    const card = document.createElement("article");
    card.className = "evidence-card";
    const heading = document.createElement("h3");
    heading.textContent = result.title || "Untitled chunk";
    const metadata = document.createElement("p");
    metadata.className = "evidence-metadata";
    const fields = [
      `Score ${Number(result.score).toFixed(3)}`,
      result.product,
      result.document_type,
      result.version,
      result.section,
      `Page ${result.page}`,
      result.extraction_method,
      `Chunk ${result.chunk_id}`,
    ].filter(Boolean);
    for (const field of fields) {
      const part = document.createElement("span");
      part.textContent = field;
      metadata.append(part);
    }
    const text = document.createElement("p");
    text.className = "evidence-text";
    text.textContent = result.text || "No chunk text was returned.";
    card.append(heading, metadata, text);
    evidenceResults.append(card);
  }
}

function showResponse(body, includedAnswer) {
  const presentation = responsePresentation(body, includedAnswer);
  setWarnings(presentation.warnings);
  setEvidence(presentation.results);

  if (body.confidence) {
    confidence.textContent = `${body.confidence} confidence`;
    confidence.hidden = false;
  } else {
    confidence.hidden = true;
  }

  answerHeading.textContent = presentation.heading;
  setAnswer(presentation.answer);
  setStatus(presentation.status, presentation.kind);
}

async function readResponse(response) {
  const text = await response.text();
  if (!text) return {};
  try {
    return JSON.parse(text);
  } catch {
    return { detail: text };
  }
}

function showRequestFailure(response, body) {
  confidence.hidden = true;
  setWarnings([]);
  setEvidence([]);
  const detail = typeof body.detail === "string" ? body.detail : "The query could not be completed.";
  const presentation = failurePresentation(response.status, detail);
  answerHeading.textContent = presentation.heading;
  setAnswer(presentation.answer);
  setStatus(presentation.status, presentation.kind);
}

function setLoading(loading) {
  submitButton.disabled = loading;
  questionInput.disabled = loading;
  searchModeInput.disabled = loading;
  includeAnswerInput.disabled = loading;
  submitButton.textContent = loading ? "Running query…" : "Run query";
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = questionInput.value.trim();
  questionError.hidden = Boolean(question);
  if (!question) {
    questionInput.focus();
    setStatus("Enter a question before running the query.", "error");
    return;
  }

  const requestBody = buildQueryRequest(question, searchModeInput.value, includeAnswerInput.checked);
  requestJson.textContent = formatJson(requestBody);
  responseJson.textContent = "Waiting for the API response…";
  setLoading(true);
  setStatus("Running the existing Knowledge Service query…");

  try {
    const response = await fetch("/v1/knowledge/query", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(requestBody),
    });
    const body = await readResponse(response);
    responseJson.textContent = formatJson(body);
    if (!response.ok) {
      showRequestFailure(response, body);
      return;
    }
    showResponse(body, requestBody.include_answer);
  } catch {
    confidence.hidden = true;
    setWarnings([]);
    setEvidence([]);
    answerHeading.textContent = "Network error";
    setAnswer("The browser could not reach the local Knowledge Service. Confirm Docker Compose is running, then retry.");
    responseJson.textContent = "No API response was received.";
    setStatus("The browser could not reach the service.", "error");
  } finally {
    setLoading(false);
  }
});

for (const copyButton of document.querySelectorAll(".copy-button")) {
  copyButton.addEventListener("click", async () => {
    const target = document.querySelector(`#${copyButton.dataset.copyTarget}`);
    if (!target) return;
    try {
      await navigator.clipboard.writeText(target.textContent);
      copyButton.textContent = "Copied";
      window.setTimeout(() => { copyButton.textContent = "Copy"; }, 1200);
    } catch {
      setStatus("Copy was not available in this browser. Select the JSON text to copy it.", "warning");
    }
  });
}
