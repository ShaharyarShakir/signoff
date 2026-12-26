import { Fragment, useState } from 'react'
import { Sources } from './Sources'
import { toBlocks, toParts } from './replyText'
import type { Source } from './types'

// One reply of the agent: its text, and the documents it used.
export function Reply({ text, sources }: { text: string; sources: Source[] }) {
  const [sourcesOpen, setSourcesOpen] = useState(false)

  function drawLine(line: string) {
    return toParts(line).map((part, index) => {
      if (part.type === 'text') return part.text
      if (part.type === 'bold') return <strong key={index} className="font-semibold">{part.text}</strong>
      // Sources arrive after the text. A number without a source is not shown.
      if (!sources[part.number - 1]) return null
      return (
        <Fragment key={index}>
          {/* This space does not break, so the number stays with its word. */}
          {'\u00a0'}
          <button
            type="button"
            aria-label={`Show source ${part.number}`}
            onClick={() => setSourcesOpen(true)}
            className="inline-grid size-5 cursor-pointer place-items-center rounded-full bg-white align-text-top text-xs font-semibold text-muted hover:text-ink"
          >
            {part.number}
          </button>
        </Fragment>
      )
    })
  }

  return (
    <>
      <div className="space-y-2">
        {toBlocks(text).map((block, index) =>
          block.type === 'list' ? (
            <ul key={index} className="list-disc space-y-1 pl-5">
              {block.lines.map((line, n) => (
                <li key={n}>{drawLine(line)}</li>
              ))}
            </ul>
          ) : (
            <p key={index} className="whitespace-pre-line">
              {drawLine(block.lines.join('\n'))}
            </p>
          ),
        )}
      </div>
      <Sources sources={sources} open={sourcesOpen} onToggle={setSourcesOpen} />
    </>
  )
}
