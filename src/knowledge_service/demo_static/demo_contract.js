export function buildQueryRequest(question, searchMode, includeAnswer) {
  return {
    question,
    filters: { product: "PolicyCenter" },
    search_mode: searchMode,
    max_results: 8,
    include_answer: includeAnswer,
    include_results: true,
  };
}

export function responsePresentation(body, includedAnswer) {
  const results = Array.isArray(body.results) ? body.results : [];
  const warnings = Array.isArray(body.warnings) ? body.warnings : [];

  if (!results.length) {
    return {
      answer: body.answer || "No matching evidence was returned for this question.",
      heading: "No matching evidence",
      kind: "warning",
      status: "No matching documentation was returned.",
      results,
      warnings,
    };
  }

  if (!includedAnswer) {
    return {
      answer: "Answer synthesis was disabled for this request. Retrieved evidence is available below.",
      heading: "Retrieval complete",
      kind: "info",
      status: "Retrieved evidence without answer synthesis.",
      results,
      warnings,
    };
  }

  if (body.answer) {
    return {
      answer: body.answer,
      heading: "Generated answer",
      kind: "info",
      status: "Query completed.",
      results,
      warnings,
    };
  }

  return {
    answer: warnings.length
      ? "Retrieved evidence is available, but answer synthesis did not complete. Review the warnings and evidence."
      : "No answer was generated for this request.",
    heading: warnings.length ? "Retrieval completed with warning" : "No generated answer",
    kind: warnings.length ? "warning" : "info",
    status: "The query completed without a generated answer.",
    results,
    warnings,
  };
}

export function failurePresentation(statusCode, detail) {
  if (statusCode === 400) {
    return {
      answer: detail,
      heading: "Question needs adjustment",
      kind: "error",
      status: "The service rejected this question (400). Shorten or adjust it and retry.",
    };
  }
  if (statusCode === 429) {
    return {
      answer: detail,
      heading: "Query temporarily unavailable",
      kind: "warning",
      status: "The service or embedding provider is rate-limited (429). Retry shortly.",
    };
  }
  return {
    answer: detail,
    heading: "Query failed",
    kind: "error",
    status: `The service returned HTTP ${statusCode}.`,
  };
}
