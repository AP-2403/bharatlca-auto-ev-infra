import { Link } from 'react-router-dom'
import { cx } from './cx'

/** The brand mark: the same in both skins and at every size. Decorative; the word next to it is the name. */
export function BrandMark({ size }: { size?: number }) {
  return <span className="brand__mark" aria-hidden="true" style={size ? { width: size, height: size, borderRadius: Math.round(size / 3.2) } : undefined} />
}

/** Mark + "BharatLCA" (+ the area: Database, Calculator, Docs, Settings). Links to the home page unless `to`
 *  says otherwise; `to={null}` makes it plain text (a loading or error screen with no router). */
export function Brand({ area, to = '/', className }: { area?: string | null; to?: string | null; className?: string }) {
  const inner = <><BrandMark />BharatLCA{area && <span className="brand__area">{area}</span>}</>
  if (to === null) return <span className={cx('brand', className)}>{inner}</span>
  return <Link to={to} className={cx('brand', className)} aria-label={area ? `BharatLCA ${area}: home page` : 'BharatLCA: home page'}>{inner}</Link>
}
