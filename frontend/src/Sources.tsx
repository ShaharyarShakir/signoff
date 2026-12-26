import type { Source } from './types'

// `[n]` in a reply means the nth source here, counting from 1.
export function Sources({ sources }: { sources: Source[] }) {
  if (sources.length === 0) return null

  return (
    <section aria-label="Sources" className="mt-3 border-t border-slate-300 pt-2 text-sm">
      <h3 className="font-semibold">Sources</h3>
      <ol className="mt-1 space-y-2">
        {sources.map((source, index) => (
          <li key={index}>
            <details>
              <summary className="cursor-pointer font-medium">
                [{index + 1}] {source.file_name}: {source.heading}
              </summary>
              <p className="whitespace-pre-wrap text-slate-600">{source.text}</p>
            </details>
          </li>
        ))}
      </ol>
    </section>
  )
}
