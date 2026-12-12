import { useTheme, type ThemeChoice } from '../theme'
import { Icon } from './Icon'
import { DEVICE_PATH, MOON_PATH, SUN_PATH } from './icons'
import { Segmented, type SegmentedOption } from './Segmented'

const THEMES: SegmentedOption<ThemeChoice>[] = [
  { value: 'light', label: 'Light', icon: <Icon d={SUN_PATH} size={16} width={1.8} /> },
  { value: 'dark', label: 'Dark', icon: <Icon d={MOON_PATH} size={16} width={1.8} /> },
  { value: 'system', label: 'Same as this device', icon: <Icon d={DEVICE_PATH} size={16} width={1.8} /> },
]

/** Light, dark, or the device's own setting (theme.ts). App skin only: the landing and sign-in pages are always
 *  dark and show no switch. */
export function ThemeSwitch({ className }: { className?: string }) {
  const [choice, setChoice] = useTheme()
  return <Segmented value={choice} options={THEMES} onChange={setChoice} label="Colour theme" iconOnly className={className} />
}
