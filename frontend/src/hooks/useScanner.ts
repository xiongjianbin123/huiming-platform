import { useEffect, useRef } from 'react'

// USB HID barcode scanner support (keyboard-emulation mode).
// Chars arrive < 50ms apart from a scanner; human typing is slower.
// Skips events when focus is inside an input/textarea/select.
export function useScanner(onScan: (barcode: string) => void) {
  const bufferRef = useRef('')
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const callbackRef = useRef(onScan)
  callbackRef.current = onScan

  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      const target = e.target as HTMLElement
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return
      if (e.key.length > 1 && e.key !== 'Enter') return

      if (e.key === 'Enter') {
        if (bufferRef.current.length > 3) {
          callbackRef.current(bufferRef.current.trim())
        }
        bufferRef.current = ''
        return
      }

      bufferRef.current += e.key
      if (timerRef.current) clearTimeout(timerRef.current)
      timerRef.current = setTimeout(() => {
        bufferRef.current = ''
      }, 100)
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => {
      window.removeEventListener('keydown', handleKeyDown)
      if (timerRef.current) clearTimeout(timerRef.current)
    }
  }, [])
}
