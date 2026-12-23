/**
 * Рендеринг Markdown, формул KaTeX, блоков размышлений <think> и источников веб-поиска.
 */

export function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function splitThinking(rawText) {
  let bodyText = rawText || "";
  let thought = "";
  let isThinkingActive = false;

  const closedThink = bodyText.match(/<think>([\s\S]*?)<\/think>/);
  if (closedThink) {
    thought = closedThink[1].trim();
    bodyText = bodyText.replace(closedThink[0], "").trimStart();
  } else if (bodyText.includes("<think>")) {
    const idx = bodyText.indexOf("<think>");
    thought = bodyText.slice(idx + 7).trim();
    bodyText = bodyText.slice(0, idx).trim();
    isThinkingActive = true;
  }
  return { thought, bodyText, isThinkingActive };
}

export function renderKatexFormula(expr, displayMode) {
  const cleanExpr = String(expr || "").trim();
  if (!cleanExpr) return "";
  if (window.katex && typeof window.katex.renderToString === "function") {
    try {
      const rendered = window.katex.renderToString(cleanExpr, {
        displayMode: Boolean(displayMode),
        throwOnError: false,
        strict: false,
        trust: false,
      });
      return displayMode
        ? `<div class="math-block">${rendered}</div>`
        : `<span class="math-inline">${rendered}</span>`;
    } catch {
      // Fallback below if KaTeX throws unexpectedly
    }
  }
  const escaped = escapeHtml(cleanExpr);
  return displayMode
    ? `<div class="math-block math-fallback"><code>${escaped}</code></div>`
    : `<code class="inline-code math-fallback">${escaped}</code>`;
}

export function renderInlineMarkdown(text) {
  let out = escapeHtml(text);

  // Ссылки [текст](https://...)
  out = out.replace(
    /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
    '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>'
  );

  // Жирный + курсив ***текст***
  out = out.replace(/\*\*\*([^*\n]+?)\*\*\*/g, "<strong><em>$1</em></strong>");

  // Жирный **текст** и __текст__
  out = out.replace(/\*\*([^*\n]+?)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/(^|[\s(>])__([^_\n]+?)__(?=$|[\s.,!?:;)<])/g, "$1<strong>$2</strong>");

  // Зачёркнутый ~~текст~~
  out = out.replace(/~~([^~\n]+?)~~/g, "<del>$1</del>");

  // Курсив *текст* (без пробелов на краях)
  out = out.replace(/(^|[^\w*])\*([^\s*\n](?:[^*\n]*?[^\s*\n])?)\*(?!\*)/g, "$1<em>$2</em>");

  return out;
}

function splitTableRow(line) {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
  if (trimmed.endsWith("|")) trimmed = trimmed.slice(0, -1);
  return trimmed.split("|").map((cell) => cell.trim());
}

function isTableSeparator(line) {
  const trimmed = line.trim();
  if (!trimmed.includes("-")) return false;
  return /^\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?$/.test(trimmed) ||
    /^\|\s*:?-{2,}:?\s*\|$/.test(trimmed);
}

function parseTableAlignments(line) {
  return splitTableRow(line).map((cell) => {
    const left = cell.startsWith(":");
    const right = cell.endsWith(":");
    if (left && right) return "center";
    if (right) return "right";
    if (left) return "left";
    return "";
  });
}

function isBlockBoundary(line, nextLine) {
  const trimmed = line.trim();
  if (!trimmed) return true;
  if (/^@@(?:CODEBLOCK|MATHBLOCK)_\d+@@$/.test(trimmed)) return true;
  if (/^#{1,4}\s+/.test(trimmed)) return true;
  if (/^(?:---+|\*\*\*+|___+)\s*$/.test(trimmed)) return true;
  if (/^>\s?/.test(trimmed)) return true;
  if (/^\s*(?:[-*+]\s+|\d+[.)]\s+)/.test(line)) return true;
  if (trimmed.includes("|") && nextLine !== undefined && isTableSeparator(nextLine)) return true;
  return false;
}

export function renderMarkdownBlocks(text) {
  const lines = text.split("\n");
  const out = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i += 1;
      continue;
    }

    // Отдельный блок кода или блочная формула
    if (/^@@(?:CODEBLOCK|MATHBLOCK)_\d+@@$/.test(trimmed)) {
      out.push(trimmed);
      i += 1;
      continue;
    }

    // Заголовки h1 - h4
    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      const level = headingMatch[1].length;
      out.push(`<h${level}>${renderInlineMarkdown(headingMatch[2])}</h${level}>`);
      i += 1;
      continue;
    }

    // Горизонтальная линия
    if (/^(?:---+|\*\*\*+|___+)\s*$/.test(trimmed)) {
      out.push("<hr />");
      i += 1;
      continue;
    }

    // Цитата (blockquote)
    if (/^>\s?/.test(trimmed)) {
      const quoteLines = [];
      while (i < lines.length && /^>\s?/.test(lines[i].trim())) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i += 1;
      }
      out.push(`<blockquote>${renderMarkdownBlocks(quoteLines.join("\n"))}</blockquote>`);
      continue;
    }

    // Таблица Markdown (GFM)
    if (trimmed.includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      const headers = splitTableRow(line);
      const alignments = parseTableAlignments(lines[i + 1]);
      i += 2;
      const rows = [];
      while (i < lines.length) {
        const rowLine = lines[i].trim();
        if (!rowLine || !rowLine.includes("|") || /^@@(?:CODEBLOCK|MATHBLOCK)_\d+@@$/.test(rowLine)) {
          break;
        }
        rows.push(splitTableRow(rowLine));
        i += 1;
      }

      const thHtml = headers
        .map((cell, idx) => {
          const align = alignments[idx] ? ` style="text-align:${alignments[idx]}"` : "";
          return `<th${align}>${renderInlineMarkdown(cell)}</th>`;
        })
        .join("");

      const tbodyHtml = rows
        .map((row) => {
          const cells = headers
            .map((_, idx) => {
              const align = alignments[idx] ? ` style="text-align:${alignments[idx]}"` : "";
              return `<td${align}>${renderInlineMarkdown(row[idx] || "")}</td>`;
            })
            .join("");
          return `<tr>${cells}</tr>`;
        })
        .join("");

      out.push(
        `<div class="md-table-wrap"><table class="md-table"><thead><tr>${thHtml}</tr></thead><tbody>${tbodyHtml}</tbody></table></div>`
      );
      continue;
    }

    // Списки (маркированные, нумерованные, вложенные, чекбоксы)
    const listStartMatch = line.match(/^(\s*)(?:([-*+])|(\d+)[.)])\s+(.+)$/);
    if (listStartMatch) {
      const stack = [];
      let listHtml = "";

      while (i < lines.length) {
        const curLine = lines[i];
        const itemMatch = curLine.match(/^(\s*)(?:([-*+])|(\d+)[.)])\s+(.+)$/);
        if (!itemMatch) break;

        const indent = itemMatch[1].replace(/\t/g, "  ").length;
        const tag = itemMatch[3] ? "ol" : "ul";
        let itemContent = itemMatch[4];

        // Поддержка чекбоксов - [ ] / - [x]
        let liClass = "";
        const taskMatch = itemContent.match(/^\[([ xX])\]\s+(.+)$/);
        if (taskMatch) {
          const checked = taskMatch[1].toLowerCase() === "x";
          liClass = ' class="md-task-item"';
          itemContent = `<span class="md-checkbox${checked ? " checked" : ""}" aria-hidden="true"></span>${renderInlineMarkdown(taskMatch[2])}`;
        } else {
          itemContent = renderInlineMarkdown(itemContent);
        }

        if (!stack.length) {
          stack.push({ tag, indent });
          listHtml += `<${tag}>`;
        } else {
          let top = stack[stack.length - 1];
          if (indent > top.indent) {
            stack.push({ tag, indent });
            listHtml += `<${tag}>`;
          } else {
            while (stack.length > 1 && indent < stack[stack.length - 1].indent) {
              const closed = stack.pop();
              listHtml += `</li></${closed.tag}>`;
            }
            top = stack[stack.length - 1];
            if (top.tag !== tag) {
              stack.pop();
              listHtml += `</li></${top.tag}><${tag}>`;
              stack.push({ tag, indent });
            } else {
              listHtml += "</li>";
            }
          }
        }

        listHtml += `<li${liClass}>${itemContent}`;
        i += 1;

        // Строки-продолжения текущего пункта списка
        while (
          i < lines.length &&
          lines[i].trim() &&
          !/^(\s*)(?:([-*+])|(\d+)[.)])\s+/.test(lines[i]) &&
          !isBlockBoundary(lines[i], lines[i + 1])
        ) {
          listHtml += `<br />${renderInlineMarkdown(lines[i].trim())}`;
          i += 1;
        }
      }

      while (stack.length) {
        const closed = stack.pop();
        listHtml += `</li></${closed.tag}>`;
      }

      out.push(listHtml);
      continue;
    }

    // Обычный абзац
    const paraLines = [];
    while (i < lines.length && !isBlockBoundary(lines[i], lines[i + 1])) {
      paraLines.push(lines[i]);
      i += 1;
    }
    if (paraLines.length) {
      out.push(`<p>${paraLines.map((l) => renderInlineMarkdown(l)).join("<br />")}</p>`);
    } else {
      out.push(`<p>${renderInlineMarkdown(line)}</p>`);
      i += 1;
    }
  }

  return out.join("");
}

export function renderMarkdown(rawText) {
  const { bodyText } = splitThinking(rawText);
  if (!bodyText) return "";

  let text = bodyText.replace(/\r\n?/g, "\n");

  const codeBlocks = [];
  const inlineCodes = [];
  const mathBlocks = [];
  const mathInlines = [];

  // 1. Защищаем блоки кода ```lang ... ```
  text = text.replace(/```([a-zA-Z0-9_+#.-]*)[ \t]*\n([\s\S]*?)```/g, (_, lang, code) => {
    const idx = codeBlocks.length;
    codeBlocks.push({ lang: lang || "code", code });
    return `\n\n@@CODEBLOCK_${idx}@@\n\n`;
  });

  // Незакрытый блок кода во время стриминга
  text = text.replace(/```([a-zA-Z0-9_+#.-]*)[ \t]*\n([\s\S]*)$/, (_, lang, code) => {
    const idx = codeBlocks.length;
    codeBlocks.push({ lang: lang || "code", code });
    return `\n\n@@CODEBLOCK_${idx}@@\n\n`;
  });

  // 2. Защищаем инлайн-код `...` (чтобы $ внутри кода не считался формулой)
  text = text.replace(/`([^`\n]+)`/g, (_, code) => {
    const idx = inlineCodes.length;
    inlineCodes.push(code);
    return `@@INLINECODE_${idx}@@`;
  });

  // 3. Извлекаем блочные формулы LaTeX: $$...$$ и \[...\]
  text = text.replace(/\$\$([\s\S]+?)\$\$/g, (_, expr) => {
    const idx = mathBlocks.length;
    mathBlocks.push(expr);
    return `\n\n@@MATHBLOCK_${idx}@@\n\n`;
  });

  text = text.replace(/\\\[([\s\S]+?)\\\]/g, (_, expr) => {
    const idx = mathBlocks.length;
    mathBlocks.push(expr);
    return `\n\n@@MATHBLOCK_${idx}@@\n\n`;
  });

  // 4. Извлекаем строчные формулы LaTeX: \(...\) и $...$
  text = text.replace(/\\\((.+?)\\\)/g, (_, expr) => {
    const idx = mathInlines.length;
    mathInlines.push(expr);
    return `@@MATHINLINE_${idx}@@`;
  });

  text = text.replace(/(^|[^\\$])\$([^\s$](?:[^$\n]*?[^\s$])?)\$(?!\$)/g, (match, prefix, expr) => {
    // Отсекаем случайные суммы вроде "$10-$20" или "$50,$100"
    if (/^\d[\d.,]*[-–—/,;:]*$/.test(expr)) {
      return match;
    }
    const idx = mathInlines.length;
    mathInlines.push(expr);
    return `${prefix}@@MATHINLINE_${idx}@@`;
  });

  // 5. Парсим блочный и строчный Markdown
  let html = renderMarkdownBlocks(text);

  // 6. Возвращаем формулы и код (через колбэк, чтобы символы $ в формулах не ломали replace)
  mathBlocks.forEach((expr, idx) => {
    const rendered = renderKatexFormula(expr, true);
    html = html.replace(`@@MATHBLOCK_${idx}@@`, () => rendered);
  });

  mathInlines.forEach((expr, idx) => {
    const rendered = renderKatexFormula(expr, false);
    html = html.replace(`@@MATHINLINE_${idx}@@`, () => rendered);
  });

  inlineCodes.forEach((code, idx) => {
    const rendered = `<code class="inline-code">${escapeHtml(code)}</code>`;
    html = html.replace(`@@INLINECODE_${idx}@@`, () => rendered);
  });

  codeBlocks.forEach((cb, idx) => {
    const escapedCode = escapeHtml(cb.code.replace(/\n$/, ""));
    const blockHtml = `
        <div class="code-block">
          <div class="code-header">
            <span>${escapeHtml(cb.lang)}</span>
            <button type="button" class="copy-code-btn">Копировать</button>
          </div>
          <pre><code>${escapedCode}</code></pre>
        </div>
      `;
    html = html.replace(`@@CODEBLOCK_${idx}@@`, () => blockHtml);
  });

  return html;
}

export function renderAssistantContent(wrapper, bubble, rawText) {
  const { thought, bodyText, isThinkingActive } = splitThinking(rawText);
  let thinkEl = wrapper.querySelector(":scope > details.thinking-box");

  if (thought || isThinkingActive) {
    if (!thinkEl) {
      thinkEl = document.createElement("details");
      thinkEl.className = "thinking-box";
      thinkEl.innerHTML =
        '<summary><svg class="thinking-chevron" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg><span class="thinking-title"></span></summary><div class="thinking-content"></div>';
      wrapper.insertBefore(thinkEl, bubble);
    }
    const titleSpan = thinkEl.querySelector(".thinking-title");
    const contentDiv = thinkEl.querySelector(".thinking-content");
    if (titleSpan) {
      titleSpan.textContent = isThinkingActive ? "Модель размышляет…" : "Размышления модели";
    }
    if (contentDiv) {
      contentDiv.textContent = thought;
      if (isThinkingActive) contentDiv.scrollTop = contentDiv.scrollHeight;
    }
    // Пока идут только размышления, не мешаем пользователю пустым пузырём ответа
    if (isThinkingActive && !bodyText) {
      bubble.classList.add("hidden");
    } else {
      bubble.classList.remove("hidden");
    }
  } else {
    if (thinkEl) thinkEl.remove();
    bubble.classList.remove("hidden");
  }

  bubble.innerHTML = bodyText ? renderMarkdown(bodyText) : "";
}

export function renderSources(wrapper, sources) {
  if (!Array.isArray(sources) || !sources.length) return;
  let bar = wrapper.querySelector(".sources-bar");
  if (!bar) {
    bar = document.createElement("div");
    bar.className = "sources-bar";
    wrapper.appendChild(bar);
  }
  bar.innerHTML = "";
  sources.forEach((src) => {
    if (!src.url || !/^https?:\/\//i.test(src.url)) return;
    const a = document.createElement("a");
    a.className = "source-chip";
    a.href = src.url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = `🌐 ${src.title || src.url}`;
    a.title = src.title || src.url;
    bar.appendChild(a);
  });
}
