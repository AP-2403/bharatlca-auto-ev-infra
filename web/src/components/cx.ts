/** Join class names, skipping whatever is false or empty: cx('btn', primary && 'btn--primary', className). */
export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ')
}
