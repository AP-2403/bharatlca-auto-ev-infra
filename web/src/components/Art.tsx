// A flat line drawing that has a light and a dark version (assets/art/<name>-light.webp and <name>-dark.webp). Both are
// in the page and the theme shows one, so the picture follows the theme switch with no script. Decoration only: the
// words beside it say the same, so it is hidden from screen readers.
import { cx } from './cx'

const FILES = import.meta.glob<string>('../assets/art/*-{light,dark}.webp', { eager: true, import: 'default' })
const file = (name: string, tone: 'light' | 'dark') => FILES[`../assets/art/${name}-${tone}.webp`]

export type ArtName =
  | 'car-bev' | 'car-petrol' | 'car-cng' | 'car-hybrid' | 'car-e3w'
  | 'stage-materials' | 'stage-parts' | 'stage-assembly' | 'stage-use' | 'stage-recycle'
  | 'note-empty' | 'note-search' | 'note-lost'
  | 'data-export' | 'data-console' | 'data-table' | 'data-linked'
  | 'pack'

export function Art({ name, className }: { name: ArtName; className?: string }) {
  return (
    <span className={cx('pic', className)} aria-hidden="true">
      <img className="pic__light" src={file(name, 'light')} alt="" loading="lazy" decoding="async" />
      <img className="pic__dark" src={file(name, 'dark')} alt="" loading="lazy" decoding="async" />
    </span>
  )
}
