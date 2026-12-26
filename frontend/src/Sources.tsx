import { documentName, withoutHeading } from './replyText'
import type { Source } from './types'

type Props = { sources: Source[]; open: boolean; onToggle: (open: boolean) => void }

// One quiet line with the document names. It opens to show the text behind the reply.
// `[n]` in a reply means the nth source here, counting from 1.
export function Sources({ sources, open, onToggle }: Props) {
  if (sources.length === 0) return null
  const names = [...new Set(sources.map((source) => documentName(source.file_name)))]

  return (
    <details open={open} onToggle={(event) => onToggle(event.currentTarget.open)} className="mt-2 text-sm text-muted">
      <summary className="cursor-pointer">From: {names.join(', ')}</summary>
      <ol className="mt-2 space-y-3 border-l-2 border-edge pl-3">
        {sources.map((source, index) => (
          <li key={index}>
            <p className="font-semibold text-ink">
              {index + 1}. {source.heading}
            </p>
            <p className="whitespace-pre-wrap">{withoutHeading(source.text)}</p>
          </li>
        ))}
      </ol>
    </details>
  )
}
