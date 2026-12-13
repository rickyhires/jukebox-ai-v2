import { ReactNode, useEffect, useRef, useState } from 'react'
import { ArrowLeft, Check, ChevronDown, CircleHelp, LoaderCircle, X, type LucideIcon } from 'lucide-react'
import { initials } from './store'

export function Modal({
  title,
  children,
  close,
  wide = false,
  side = false,
  small = false,
}: {
  title: string
  children: ReactNode
  close: () => void
  wide?: boolean
  side?: boolean
  small?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const el = ref.current!
    el.showModal()
    return () => el.close()
  }, [])
  return (
    <dialog
      aria-label={title}
      ref={ref}
      className={side ? 'drawer' : wide ? 'wide' : small ? 'small' : ''}
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
      onClick={(e) => {
        if (
          e.target === ref.current &&
          !(
            e.clientX >= ref.current.getBoundingClientRect().left &&
            e.clientX <= ref.current.getBoundingClientRect().right &&
            e.clientY >= ref.current.getBoundingClientRect().top &&
            e.clientY <= ref.current.getBoundingClientRect().bottom
          )
        )
          close()
      }}
    >
      <div className="dialogTitle">
        <h2>{title}</h2>
        <IconBtn icon={X} title="Close" onClick={close} />
      </div>
      {children}
    </dialog>
  )
}
export function IconBtn({
  icon: Icon,
  title,
  onClick,
  active,
  disabled,
}: {
  icon: LucideIcon
  title: string
  onClick: () => void
  active?: boolean
  disabled?: boolean
}) {
  return (
    <button
      className={'iconBtn ' + (active ? 'active' : '')}
      type="button"
      aria-label={title}
      title={title}
      disabled={disabled}
      onClick={onClick}
    >
      <Icon />
    </button>
  )
}
export function Menu({
  label,
  children,
  side = 'right',
  style = 'outline',
  title,
}: {
  label: ReactNode
  children: ReactNode
  side?: 'right' | 'left'
  style?: string
  title?: string
}) {
  const [expanded, set] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    function away(e: Event) {
      if (!ref.current?.contains(e.target as Node)) set(false)
    }
    addEventListener('pointerdown', away)
    return () => removeEventListener('pointerdown', away)
  }, [])
  return (
    <div
      className="menu"
      ref={ref}
      onKeyDown={(e) => {
        if (e.key === 'Escape') set(false)
      }}
    >
      <button aria-label={title} className={style} aria-expanded={expanded} onClick={() => set(!expanded)}>
        {label}
      </button>
      {expanded && (
        <div className={'dropdown ' + side} onClick={() => set(false)}>
          {children}
        </div>
      )}
    </div>
  )
}
export function Picker({
  value,
  options,
  onChange,
  icon: Icon,
}: {
  value: string
  options: string[]
  onChange: (s: string) => void
  icon?: LucideIcon
}) {
  return (
    <Menu
      label={
        <>
          {Icon && <Icon />}
          <span className="clip">{value}</span>
          <ChevronDown size={14} />
        </>
      }
    >
      {options.map((v) => (
        <button key={v} onClick={() => onChange(v)}>
          {v}
          {v === value && <Check className="end" />}
        </button>
      ))}
    </Menu>
  )
}
export const Loader = () => (
  <div className="center loading">
    <LoaderCircle className="spin" /> Loading…
  </div>
)
export const Avatar = ({ name }: { name: string }) => (
  <div className={'avatar hue' + (name.charCodeAt(0) % 5)}>{initials(name)}</div>
)
export const Info = ({ title }: { title: string }) => (
  <span title={title} aria-label={title} tabIndex={0} className="info">
    <CircleHelp size={14} />
  </span>
)
export const Back = ({ fn }: { fn: () => void }) => (
  <button className="plain" type="button" onClick={fn}>
    <ArrowLeft />
    Back
  </button>
)
export function Empty({
  icon: Icon,
  title,
  detail,
  children,
}: {
  icon: LucideIcon
  title: string
  detail?: string
  children?: ReactNode
}) {
  return (
    <div className="empty">
      <div className="emptyIcon">
        <Icon />
      </div>
      <h3>{title}</h3>
      {detail && <p>{detail}</p>}
      {children}
    </div>
  )
}
export const Title = ({ title, children }: { title: string; children?: ReactNode }) => (
  <div className="pageTitle">
    <h1>{title}</h1>
    <div className="row">{children}</div>
  </div>
)
export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  )
}
