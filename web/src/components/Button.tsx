// The one button. A link that looks like a button is the same component with `to` (inside the app) or `href`.
import type { AnchorHTMLAttributes, ButtonHTMLAttributes, ReactNode, Ref } from 'react'
import { Link } from 'react-router-dom'
import { buttonClass, type ButtonSize, type ButtonVariant } from './buttonClass'
import { cx } from './cx'
import { Icon } from './Icon'

type Common = {
  /** secondary (default, bordered), primary (the one main action), ghost (quiet), danger, danger-solid */
  variant?: ButtonVariant
  size?: ButtonSize
  /** the action is running: shows a spinner, stays focusable, ignores presses */
  busy?: boolean
  /** as wide as its container */
  block?: boolean
  iconStart?: ReactNode
  className?: string
  children?: ReactNode
}
type AsButton = Common & Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'className' | 'children'> & { to?: undefined; href?: undefined; ref?: Ref<HTMLButtonElement> }
type AsLink = Common & Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'className' | 'children' | 'href'> & { to: string; href?: undefined; replace?: boolean; state?: unknown; ref?: Ref<HTMLAnchorElement> }
type AsAnchor = Common & Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'className' | 'children'> & { href: string; to?: undefined; ref?: Ref<HTMLAnchorElement> }
export type ButtonProps = AsButton | AsLink | AsAnchor

export function Button(props: ButtonProps) {
  const { variant, size, busy, block, iconStart, className, children, ...rest } = props
  const cls = buttonClass({ variant, size, block, className })
  const inner = <>{busy ? <span className="btn__spin" aria-hidden="true" /> : iconStart}{children}</>
  if ('to' in rest && rest.to !== undefined) {
    const { to, ...a } = rest
    return <Link to={to} className={cls} {...a}>{inner}</Link>
  }
  if ('href' in rest && rest.href !== undefined) {
    return <a className={cls} {...(rest as AnchorHTMLAttributes<HTMLAnchorElement>)}>{inner}</a>
  }
  const { onClick, type, ...b } = rest as ButtonHTMLAttributes<HTMLButtonElement> & { ref?: Ref<HTMLButtonElement> }
  return (
    <button type={type ?? 'button'} className={cls} aria-busy={busy || undefined} aria-disabled={busy || undefined}
      onClick={busy ? (e) => e.preventDefault() : onClick} {...b}>{inner}</button>
  )
}

type IconButtonProps = {
  /** what it does, in words: becomes the accessible name and the tooltip */
  label: string
  /** a path from components/icons.ts, or any node */
  icon: string | ReactNode
  variant?: ButtonVariant
  size?: ButtonSize
  to?: string
  className?: string
} & Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'className' | 'children' | 'aria-label'> & { ref?: Ref<HTMLButtonElement> }

/** A round button that shows only an icon. `label` is required, so it always has a name. */
export function IconButton({ label, icon, variant = 'ghost', size, to, className, ...rest }: IconButtonProps) {
  const cls = cx(buttonClass({ variant, size }), 'btn--icon', className)
  const inner = typeof icon === 'string' ? <Icon d={icon} /> : icon
  if (to !== undefined) {
    const { 'aria-current': current } = rest as { 'aria-current'?: AnchorHTMLAttributes<HTMLAnchorElement>['aria-current'] }
    return <Link to={to} className={cls} aria-label={label} title={label} aria-current={current}>{inner}</Link>
  }
  return <button type="button" className={cls} aria-label={label} title={label} {...rest}>{inner}</button>
}
