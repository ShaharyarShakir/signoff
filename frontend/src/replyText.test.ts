import { expect, test } from 'vitest'
import { documentName, toBlocks, toParts, withoutHeading } from './replyText'

test('splits a reply into paragraphs and lists', () => {
  expect(toBlocks('## Returns\nYou have 30 days.\n\nExcept:\n- Sale items\n\n* Used items\nThanks')).toEqual([
    { type: 'text', lines: ['Returns', 'You have 30 days.'] },
    { type: 'text', lines: ['Except:'] },
    { type: 'list', lines: ['Sale items', 'Used items'] },
    { type: 'text', lines: ['Thanks'] },
  ])
})

test('hides a citation that has only half arrived', () => {
  expect(toBlocks('30 days [1')).toEqual([{ type: 'text', lines: ['30 days'] }])
  expect(toBlocks('30 days [1]')).toEqual([{ type: 'text', lines: ['30 days [1]'] }])
})

test('finds bold text and citations in a line', () => {
  expect(toParts('**30 days** [1][2]. 2 * 3')).toEqual([
    { type: 'bold', text: '30 days' },
    { type: 'citation', number: 1 },
    { type: 'citation', number: 2 },
    { type: 'text', text: '. 2 * 3' },
  ])
})

test('makes a readable name from a file name', () => {
  expect(documentName('returns-and-refunds.docx')).toBe('Returns and refunds')
})

test('removes the heading at the start of a source', () => {
  expect(withoutHeading('### Electric items\n\nOne year.')).toBe('One year.')
  expect(withoutHeading('One year.')).toBe('One year.')
})
