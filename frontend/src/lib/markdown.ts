const ALLOWED_LINK = /^(?:https?:\/\/|mailto:|\/|#|\.\/|\.\.\/)/i;

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function renderInline(text: string): string {
  let out = escapeHtml(text);
  out = out.replace(/`([^`]+)`/g, (_m, code: string) => `<code>${code}</code>`);
  out = out.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  out = out.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_whole, label: string, href: string) => {
    if (!ALLOWED_LINK.test(href)) return label;
    const external = /^https?:\/\//i.test(href);
    const attrs = external ? ' target="_blank" rel="noopener noreferrer"' : '';
    return `<a href="${href}"${attrs}>${label}${external ? ' ↗' : ''}</a>`;
  });
  return out;
}

/**
 * Minimal, dependency-free Markdown renderer for site-level about pages.
 * Supports headings (# to ######), paragraphs, unordered lists, bold, inline
 * code and safe links. Raw HTML is escaped.
 */
export function renderMarkdown(markdown: string): string {
  return renderMarkdownInternal(markdown).html;
}

export interface MarkdownSection {
  id: string;
  label: string;
}

export interface MarkdownRenderResult {
  html: string;
  /** Level-2 headings in document order, each with a generated anchor id. */
  sections: MarkdownSection[];
}

function plainInline(text: string): string {
  return text
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .trim();
}

/**
 * Render Markdown and give every level-2 heading a stable anchor id so a page
 * rail can jump between sections. `renderMarkdown` keeps the plain output.
 */
export function renderMarkdownWithSections(
  markdown: string,
  sectionPrefix = 'section',
): MarkdownRenderResult {
  return renderMarkdownInternal(markdown, sectionPrefix);
}

function renderMarkdownInternal(markdown: string, sectionPrefix?: string): MarkdownRenderResult {
  const lines = markdown.replace(/\r\n?/g, '\n').split('\n');
  const html: string[] = [];
  const sections: MarkdownSection[] = [];
  let sectionCount = 0;
  let paragraph: string[] = [];
  let listItems: string[] = [];

  const flushParagraph = () => {
    if (paragraph.length) {
      html.push(`<p>${renderInline(paragraph.join(' ').trim())}</p>`);
      paragraph = [];
    }
  };
  const flushList = () => {
    if (listItems.length) {
      html.push(`<ul>${listItems.map((item) => `<li>${renderInline(item)}</li>`).join('')}</ul>`);
      listItems = [];
    }
  };

  for (const rawLine of lines) {
    const line = rawLine.trimEnd();
    if (!line.trim()) {
      flushParagraph();
      flushList();
      continue;
    }
    const heading = /^(#{1,6})\s+(.*)$/.exec(line);
    if (heading) {
      flushParagraph();
      flushList();
      const level = heading[1].length;
      const content = heading[2].trim();
      let idAttr = '';
      if (sectionPrefix && level === 2) {
        sectionCount += 1;
        const id = `${sectionPrefix}-${sectionCount}`;
        idAttr = ` id="${id}"`;
        sections.push({ id, label: plainInline(content) });
      }
      html.push(`<h${level}${idAttr}>${renderInline(content)}</h${level}>`);
      continue;
    }
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line);
    if (bullet) {
      flushParagraph();
      listItems.push(bullet[1].trim());
      continue;
    }
    flushList();
    paragraph.push(line.trim());
  }
  flushParagraph();
  flushList();
  return { html: html.join('\n'), sections };
}