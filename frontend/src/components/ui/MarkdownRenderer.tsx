/**
 * MarkdownRenderer — renders LLM markdown output in a dark-theme prose style.
 *
 * Uses react-markdown + remark-gfm for GitHub Flavored Markdown (tables,
 * task lists, strikethrough, autolinks). Every element is styled to match
 * the navy design system; code blocks distinguish block vs inline.
 */
import { createContext, useContext } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { Components } from 'react-markdown'

// Context flag so the `code` component can tell whether it lives inside a
// `pre` (block code) or stands alone (inline code).
const InsidePreCtx = createContext(false)

function useInsidePre() {
  return useContext(InsidePreCtx)
}

// ── Custom element renderers ──────────────────────────────────────────────────

const components: Components = {
  // ── Headings ────────────────────────────────────────────────────────────────
  h1: ({ children }) => (
    <h1 className="text-[18px] font-bold text-white mt-7 mb-3 first:mt-0 pb-2 border-b border-navy-700/60 leading-snug">
      {children}
    </h1>
  ),
  h2: ({ children }) => (
    <h2 className="text-[16px] font-semibold text-white mt-6 mb-2.5 first:mt-0 leading-snug">
      {children}
    </h2>
  ),
  h3: ({ children }) => (
    <h3 className="text-[14px] font-semibold text-navy-100 mt-5 mb-2 first:mt-0 leading-snug">
      {children}
    </h3>
  ),
  h4: ({ children }) => (
    <h4 className="text-[13px] font-semibold text-navy-200 mt-4 mb-1.5 first:mt-0 uppercase tracking-wide">
      {children}
    </h4>
  ),

  // ── Paragraph ───────────────────────────────────────────────────────────────
  p: ({ children }) => (
    <p className="text-[14px] leading-[1.75] text-navy-100 mb-3.5 last:mb-0">
      {children}
    </p>
  ),

  // ── Inline ──────────────────────────────────────────────────────────────────
  strong: ({ children }) => (
    <strong className="font-semibold text-white">{children}</strong>
  ),
  em: ({ children }) => (
    <em className="italic text-navy-200">{children}</em>
  ),
  del: ({ children }) => (
    <del className="line-through text-navy-400">{children}</del>
  ),

  // ── Code ────────────────────────────────────────────────────────────────────
  // `pre` wraps all fenced code blocks; we signal to `code` via context.
  pre: ({ children }) => (
    <InsidePreCtx.Provider value={true}>
      <div className="my-4 rounded-xl overflow-hidden border border-navy-700/80 bg-navy-950 group">
        <div className="flex items-center justify-between px-4 py-2 bg-navy-800/60 border-b border-navy-700/50">
          <span className="text-[10px] font-medium text-navy-500 uppercase tracking-widest">Code</span>
        </div>
        <pre className="p-4 overflow-x-auto leading-relaxed">
          {children}
        </pre>
      </div>
    </InsidePreCtx.Provider>
  ),
  code: ({ children, className }) => {
    const insidePre = useInsidePre()  // eslint-disable-line react-hooks/rules-of-hooks
    const hasLanguage = /^language-/.test(className ?? '')

    if (insidePre || hasLanguage) {
      // Block code — inside a pre container, no background box of its own
      return (
        <code className={`font-mono text-[13px] text-navy-200 ${className ?? ''}`}>
          {children}
        </code>
      )
    }
    // Inline code
    return (
      <code className="font-mono text-[0.82em] bg-navy-700/70 text-emerald-300 px-1.5 py-0.5 rounded-md border border-navy-600/50">
        {children}
      </code>
    )
  },

  // ── Lists ────────────────────────────────────────────────────────────────────
  ul: ({ children }) => (
    <ul className="list-disc list-outside pl-5 mb-3.5 space-y-1.5 text-[14px] text-navy-100 leading-[1.7] last:mb-0">
      {children}
    </ul>
  ),
  ol: ({ children }) => (
    <ol className="list-decimal list-outside pl-5 mb-3.5 space-y-1.5 text-[14px] text-navy-100 leading-[1.7] last:mb-0">
      {children}
    </ol>
  ),
  li: ({ children }) => (
    <li className="pl-0.5 marker:text-navy-500 [&>p]:mb-0 [&>p]:inline">
      {children}
    </li>
  ),

  // ── Blockquote ──────────────────────────────────────────────────────────────
  blockquote: ({ children }) => (
    <blockquote className="my-4 pl-4 border-l-[3px] border-accent/50 text-navy-300 italic [&>p]:mb-0 [&>p]:text-navy-300">
      {children}
    </blockquote>
  ),

  // ── Table (GFM) ─────────────────────────────────────────────────────────────
  table: ({ children }) => (
    <div className="my-4 overflow-x-auto rounded-xl border border-navy-700">
      <table className="w-full border-collapse text-[13px]">
        {children}
      </table>
    </div>
  ),
  thead: ({ children }) => (
    <thead className="bg-navy-800/80">{children}</thead>
  ),
  tbody: ({ children }) => (
    <tbody className="divide-y divide-navy-700/50">{children}</tbody>
  ),
  tr: ({ children }) => (
    <tr className="even:bg-navy-800/30 hover:bg-navy-700/30 transition-colors">
      {children}
    </tr>
  ),
  th: ({ children }) => (
    <th className="text-left px-4 py-2.5 text-[12px] font-semibold text-navy-200 uppercase tracking-wide border-r border-navy-700/50 last:border-r-0">
      {children}
    </th>
  ),
  td: ({ children }) => (
    <td className="px-4 py-2.5 text-navy-200 border-r border-navy-700/30 last:border-r-0 align-top">
      {children}
    </td>
  ),

  // ── Links ────────────────────────────────────────────────────────────────────
  a: ({ href, children }) => (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="text-accent underline underline-offset-2 hover:text-accent-hover transition-colors"
    >
      {children}
    </a>
  ),

  // ── Horizontal rule ──────────────────────────────────────────────────────────
  hr: () => <hr className="my-5 border-navy-700/60" />,
}

// ── Public API ────────────────────────────────────────────────────────────────

interface Props {
  content: string
  className?: string
}

export function MarkdownRenderer({ content, className = '' }: Props) {
  return (
    <div className={`ai-prose ${className}`}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {content}
      </ReactMarkdown>
    </div>
  )
}
