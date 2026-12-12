// Markdown -> safe HTML for the documentation pages: marked renders, DOMPurify sanitises (A-DOCS-03).
// Links between the bundled .md files become app routes, links to other repository files go to GitHub,
// links to other sites open in a new tab (A-DOCS-04).
import DOMPurify from 'dompurify'
import { Marked, Renderer, TextRenderer, type Tokens } from 'marked'

export const REPO = 'https://github.com/AP-2403/bharatlca-auto-ev-infra'

export type Heading = { id: string; depth: number; text: string }
export type Rendered = { html: string; title: string; headings: Heading[] }

const SCHEME = /^[a-z][a-z0-9+.-]*:/i

/** Resolve `rel` against the directory `base` (repository-relative, '' = root); null if it climbs above the root. */
export function resolvePath(base: string, rel: string): string | null {
  const parts = base ? base.split('/').filter(Boolean) : []
  for (const p of rel.split('/')) {
    if (p === '' || p === '.') continue
    if (p === '..') { if (!parts.length) return null; parts.pop() } else parts.push(p)
  }
  return parts.join('/')
}

/**
 * Where a link in a Markdown file should point inside the app.
 * @param href   the link as written
 * @param base   directory of the file it is written in, relative to the repository root ('docs', or '' for README.md)
 * @param slugOf repository path of a bundled .md file -> its slug (undefined when the file is not in the docs)
 */
export function rewriteHref(href: string, base: string, slugOf: (path: string) => string | undefined): string {
  if (!href || href.startsWith('#') || SCHEME.test(href) || href.startsWith('//')) return href
  const cut = href.search(/[?#]/)
  const path = cut < 0 ? href : href.slice(0, cut)
  const tail = cut < 0 ? '' : href.slice(cut)
  const full = path.startsWith('/') ? resolvePath('', path) : resolvePath(base, path)
  if (full === null || full === '') return `${REPO}${tail.startsWith('#') ? tail : ''}`
  const slug = slugOf(full)
  if (slug) return `/docs/${slug}${tail.startsWith('#') ? tail : ''}`
  return `${REPO}/blob/main/${full.split('/').map(encodeURIComponent).join('/')}${tail}`
}

export const isExternal = (href: string) => /^https?:\/\//i.test(href) || href.startsWith('//')

const ENTITIES: Record<string, string> = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#39;': "'" }
const decode = (s: string) => s.replace(/&(amp|lt|gt|quot|#39);/g, (m) => ENTITIES[m])
const escape = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

/** GitHub-style heading anchor: lower case, punctuation dropped, spaces to hyphens. */
export function slugify(text: string): string {
  return text.toLowerCase().trim().replace(/[^\p{L}\p{N}\s_-]/gu, '').replace(/\s/g, '-') || 'section'
}

/**
 * Render one Markdown document.
 * @param md     the Markdown source
 * @param base   directory of the source file relative to the repository root, for resolving relative links
 * @param slugOf repository path of a bundled .md file -> its slug
 */
export function renderMarkdown(md: string, base: string, slugOf: (path: string) => string | undefined): Rendered {
  const headings: Heading[] = []
  const used = new Map<string, number>()
  let title = ''
  const text = new TextRenderer()
  const marked = new Marked({
    gfm: true,
    walkTokens(token) {
      if (token.type === 'link') token.href = rewriteHref(token.href, base, slugOf)
    },
    renderer: {
      heading(this: Renderer, token: Tokens.Heading) {
        const inner = this.parser.parseInline(token.tokens)
        const plain = decode(this.parser.parseInline(token.tokens, text)).trim()
        let id = slugify(plain)
        // DOMPurify drops ids that would shadow document properties (e.g. "forms"); keep them unique and safe.
        if (id in document || id in HTMLFormElement.prototype) id = `${id}-section`
        const n = used.get(id) ?? 0
        used.set(id, n + 1)
        if (n) id = `${id}-${n}`
        if (token.depth === 1 && !title) title = plain
        if (token.depth === 2 || token.depth === 3) headings.push({ id, depth: token.depth, text: plain })
        return `<h${token.depth} id="${escape(id)}">${inner}</h${token.depth}>\n`
      },
      table(this: Renderer, token: Tokens.Table) {
        // wide tables scroll inside their own box; tabindex lets keyboard users scroll it
        // the hint under it is shown only when the table really is wider than the page (DocsApp marks those)
        return `<div class="doc-table" tabindex="0" role="region" aria-label="Table">${Renderer.prototype.table.call(this, token)}</div>\n<p class="doc-table-hint">Scroll sideways to see the rest of the table.</p>\n`
      },
      code(this: Renderer, token: Tokens.Code) {
        // a Copy button over each block of code (DocsApp copies the block's text when it is pressed)
        return `<div class="doc-code"><button type="button" class="doc-copy" aria-label="Copy this code">Copy</button>${Renderer.prototype.code.call(this, token)}</div>\n`
      },
      tablecell(this: Renderer, token: Tokens.TableCell) {
        // short single-word cells (IDs such as A-N1-01, years, numbers) do not break across lines
        const html = Renderer.prototype.tablecell.call(this, token)
        return /^\S{1,24}$/.test(token.text.trim()) ? html.replace(/^<(td|th)/, '<$1 class="nw"') : html
      },
      link(this: Renderer, token: Tokens.Link) {
        const html = Renderer.prototype.link.call(this, token)
        return isExternal(token.href) ? html.replace(/^<a /, '<a target="_blank" rel="noreferrer" ') : html
      },
      // The docs carry no intended raw HTML; text such as 'production, <vehicle>' is shown as written.
      html(token: Tokens.HTML | Tokens.Tag) {
        return escape(token.text)
      },
    },
  })
  const raw = marked.parse(md, { async: false })
  const html = DOMPurify.sanitize(raw, { ADD_ATTR: ['target'], USE_PROFILES: { html: true } })
  return { html, title, headings }
}
