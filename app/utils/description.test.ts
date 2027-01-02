import { describe, expect, test } from 'bun:test'
import { formatDescription } from './description'

const bullet = '\u2022'

describe('formatDescription', () => {
  test('converts line-leading markers into bullets', () => {
    expect(formatDescription('- item')).toBe(`${bullet} item`)
    expect(formatDescription('> item')).toBe(`${bullet} item`)
    expect(formatDescription('* item')).toBe(`${bullet} item`)
    expect(formatDescription('+ item')).toBe(`${bullet} item`)
    expect(formatDescription('  - indented')).toBe(`  ${bullet} indented`)
    expect(formatDescription('-')).toBe(bullet)
  })

  test('leaves inline hyphens and signed text untouched', () => {
    expect(formatDescription('a-b')).toBe('a-b')
    expect(formatDescription('hello - world')).toBe('hello - world')
    expect(formatDescription('-5 years later')).toBe('-5 years later')
    expect(formatDescription('-> arrow')).toBe('-> arrow')
  })

  test('preserves lines and normalizes CRLF', () => {
    expect(formatDescription('intro\r\n- one\r\n- two')).toBe(
      `intro\n${bullet} one\n${bullet} two`,
    )
  })

  test('handles empty input', () => {
    expect(formatDescription('')).toBe('')
    expect(formatDescription(null)).toBe('')
    expect(formatDescription(undefined)).toBe('')
  })
})
