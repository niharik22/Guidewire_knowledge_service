const INLINE_TOKENS = /(`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__|\*[^*\n]+\*|_[^_\n]+_)/g;

function appendText(container, value) {
  container.append(document.createTextNode(value));
}

function appendInlineMarkdown(container, value) {
  let position = 0;
  for (const match of value.matchAll(INLINE_TOKENS)) {
    const token = match[0];
    appendText(container, value.slice(position, match.index));
    const node = document.createElement(
      token.startsWith("`") ? "code" : token.startsWith("**") || token.startsWith("__") ? "strong" : "em",
    );
    node.textContent = token.startsWith("`") ? token.slice(1, -1) : token.slice(token.startsWith("**") || token.startsWith("__") ? 2 : 1, token.startsWith("**") || token.startsWith("__") ? -2 : -1);
    container.append(node);
    position = (match.index ?? 0) + token.length;
  }
  appendText(container, value.slice(position));
}

function appendParagraph(container, lines) {
  const paragraph = document.createElement("p");
  appendInlineMarkdown(paragraph, lines.join(" "));
  container.append(paragraph);
}

function appendList(container, lines, start, ordered) {
  const list = document.createElement(ordered ? "ol" : "ul");
  let index = start;
  const pattern = ordered ? /^\d+[.)]\s+(.+)$/ : /^[-+*]\s+(.+)$/;
  while (index < lines.length) {
    const match = lines[index].match(pattern);
    if (!match) break;
    const item = document.createElement("li");
    appendInlineMarkdown(item, match[1]);
    list.append(item);
    index += 1;
  }
  container.append(list);
  return index;
}

function appendCodeBlock(container, lines, start) {
  const codeLines = [];
  let index = start + 1;
  while (index < lines.length && !lines[index].startsWith("```")) {
    codeLines.push(lines[index]);
    index += 1;
  }
  const pre = document.createElement("pre");
  const code = document.createElement("code");
  code.textContent = codeLines.join("\n");
  pre.append(code);
  container.append(pre);
  return index < lines.length ? index + 1 : index;
}

/**
 * Render a deliberately small Markdown subset with DOM text nodes only.
 * Model-supplied HTML is always text, never executable markup.
 */
export function renderMarkdown(container, markdown) {
  container.replaceChildren();
  const lines = markdown.split("\n");
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) {
      index += 1;
      continue;
    }
    if (line.startsWith("```")) {
      index = appendCodeBlock(container, lines, index);
      continue;
    }
    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (heading) {
      const node = document.createElement(`h${heading[1].length + 2}`);
      appendInlineMarkdown(node, heading[2]);
      container.append(node);
      index += 1;
      continue;
    }
    if (/^\d+[.)]\s+/.test(line)) {
      index = appendList(container, lines, index, true);
      continue;
    }
    if (/^[-+*]\s+/.test(line)) {
      index = appendList(container, lines, index, false);
      continue;
    }

    const paragraph = [];
    while (
      index < lines.length
      && lines[index].trim()
      && !lines[index].startsWith("```")
      && !/^(#{1,3})\s+|^\d+[.)]\s+|^[-+*]\s+/.test(lines[index])
    ) {
      paragraph.push(lines[index]);
      index += 1;
    }
    appendParagraph(container, paragraph);
  }
}
