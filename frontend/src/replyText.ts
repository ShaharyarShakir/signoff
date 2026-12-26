// Turns the model's text into parts that the chat can draw. The prompt asks for
// plain sentences, but models still send some Markdown: lists, bold and headings.

export type Block = { type: 'text' | 'list'; lines: string[] }

export function toBlocks(text: string): Block[] {
  const blocks: Block[] = []
  let newBlock = true
  // The end can be half a citation, such as "[1", while the reply streams.
  for (const raw of text.replace(/\s*\[\d*$/, '').split('\n')) {
    const line = raw.trim()
    if (!line) {
      newBlock = true
      continue
    }
    const item = line.match(/^[-*•]\s+(.*)/)
    const type = item ? 'list' : 'text'
    const content = item ? item[1] : line.replace(/^#+\s+/, '')
    const last = blocks[blocks.length - 1]
    // A blank line between two list items does not end the list.
    if (last?.type === type && (type === 'list' || !newBlock)) last.lines.push(content)
    else blocks.push({ type, lines: [content] })
    newBlock = false
  }
  return blocks
}

export type Part =
  | { type: 'text'; text: string }
  | { type: 'bold'; text: string }
  | { type: 'citation'; number: number }

export function toParts(line: string): Part[] {
  return line
    .split(/(\*\*[^*]+\*\*|\s*\[\d+\])/)
    .filter(Boolean)
    .map((part): Part => {
      const citation = part.match(/^\s*\[(\d+)\]$/)
      if (citation) return { type: 'citation', number: Number(citation[1]) }
      if (/^\*\*[^*]+\*\*$/.test(part)) return { type: 'bold', text: part.slice(2, -2) }
      return { type: 'text', text: part }
    })
}

// "returns-and-refunds.docx" becomes "Returns and refunds".
export function documentName(fileName: string): string {
  const words = fileName.replace(/\.[^.]+$/, '').replace(/[-_]+/g, ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

// A source starts with its own Markdown heading, which the page already shows.
export function withoutHeading(text: string): string {
  return text.replace(/^#+ .*\n+/, '')
}
