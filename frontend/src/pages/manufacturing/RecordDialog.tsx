import { useEffect, useRef } from 'react'

export default function RecordDialog({ title, busy, onClose, children, className='' }: { title: string; busy: boolean; onClose: () => void; children: React.ReactNode; className?:string }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { dialog.current?.showModal() }, [])
  return <dialog ref={dialog} className={'mf-modal '+className} aria-label={title} onCancel={event => { if (busy) event.preventDefault(); else onClose() }}><header><h2>{title}</h2><button aria-label="关闭关联表单" disabled={busy} onClick={onClose}>×</button></header>{children}</dialog>
}
