import type { Source } from './types'

// `[n]` in a reply means the nth source here, counting from 1.
export function Sources({ sources }: { sources: Source[] }) {
  if (sources.length === 0) return null

  return (
    <section aria-label="Sources" className="mt-2 text-sm">
      <h4 className="sr-only">Sources</h4>
      <ol className="space-y-1">
        {sources.map((source, index) => (
          <li key={index}>
            <details className="rounded-lg bg-white px-2 py-1">
              <summary className="cursor-pointer font-semibold">
                [{index + 1}] {source.file_name}: {source.heading}
              </summary>
              <p className="mt-1 whitespace-pre-wrap text-muted">{source.text}</p>
            </details>
          </li>
        ))}
      </ol>
    </section>
  )
}
