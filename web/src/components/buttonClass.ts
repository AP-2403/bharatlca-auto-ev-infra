import { cx } from './cx'

export type ButtonVariant = 'secondary' | 'primary' | 'ghost' | 'danger' | 'danger-solid'
export type ButtonSize = 'sm' | 'md' | 'lg'

/** The class list of a button, for the rare element that cannot be a <Button> (a <summary>, a <label> for a file). */
export function buttonClass({ variant = 'secondary', size = 'md', block, className }: { variant?: ButtonVariant; size?: ButtonSize; block?: boolean; className?: string } = {}): string {
  return cx('btn', variant !== 'secondary' && `btn--${variant}`, size !== 'md' && `btn--${size}`, block && 'btn--block', className)
}
