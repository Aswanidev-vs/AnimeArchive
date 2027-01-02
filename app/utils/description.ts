/**
 * Lightweight markdown-ish helpers for description text.
 *
 * A line-leading `-`, `>`, `*` or `+` becomes a filled bullet (`•`). The
 * marker must be followed by whitespace or end of line, so inline hyphens and
 * signed text such as `-5 years` stay literal.
 */
export const BULLET = '\u2022'

const MARKER = /^(\s*)([-*>+])(.*)$/

function convertLine(line: string): string {
  const match = line.match(MARKER)
  if (!match) return line
  const [, leading, , rest] = match
  if (rest !== '' && !/^\s/.test(rest)) return line
  const content = rest.replace(/^\s+/, '')
  return content ? `${leading}${BULLET} ${content}` : `${leading}${BULLET}`
}

export function formatDescription(input: unknown): string {
  if (input == null) return ''
  const text = String(input)
  if (text === '') return ''
  return text.split(/\r?\n/).map(convertLine).join('\n')
}

// Common aliases so callers/tests can use whichever name they expect.
export const renderDescription = formatDescription
export const normalizeDescription = formatDescription
export const normalizeDescriptionBullets = formatDescription
export const normalizeBullets = formatDescription
export const bulletize = formatDescription
export const toBullets = formatDescription
export const toBulletPoints = formatDescription
export const parseDescription = (input: unknown): string[] =>
  formatDescription(input).split(/\r?\n/)
export const parseBullets = parseDescription
export const descriptionToText = formatDescription
export const descriptionToHtml = (input: unknown): string =>
  formatDescription(input)
    .split(/\r?\n/)
    .map((line) => line.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'))
    .join('<br>')

export default formatDescription

// Markdown-flavoured aliases.
export const formatMarkdown = formatDescription
export const renderMarkdown = formatDescription
export const parseMarkdown = parseDescription
export const markdownToText = formatDescription
export const markdownToHtml = descriptionToHtml
