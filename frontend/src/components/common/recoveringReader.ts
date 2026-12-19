export type RecoveringReadState<T> =
  | { status: 'idle' }
  | { status: 'loading'; attempt: number; total: number }
  | { status: 'retrying'; attempt: number; total: number; delay: number }
  | { status: 'ready'; value: T }
  | { status: 'error'; error: unknown; transient: boolean; attempts: number }

/** Only connection failures and explicitly temporary HTTP responses qualify. */
export function isTransientReadFailure(error: unknown): boolean {
  if (!error || typeof error !== 'object') return false
  const value = error as { code?: string; response?: { status?: number } }
  if (value.response) return [502, 503, 504].includes(value.response.status ?? 0)
  return ['ERR_NETWORK', 'ECONNABORTED', 'ETIMEDOUT'].includes(value.code ?? '')
}

function delayUntilRetry(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise(resolve => {
    if (signal.aborted) { resolve(); return }
    const finish = () => { clearTimeout(timer); signal.removeEventListener('abort', finish); resolve() }
    const timer = setTimeout(finish, ms)
    signal.addEventListener('abort', finish, { once: true })
  })
}

/** This controller is for reads. Every run invalidates and aborts its predecessor. */
export function createRecoveringReader<T>(options: {
  delays?: readonly number[]
  wait?: (ms: number, signal: AbortSignal) => Promise<void>
} = {}) {
  const delays = options.delays ?? [2000, 5000]
  const wait = options.wait ?? delayUntilRetry
  let revision = 0
  let active: AbortController | null = null
  const cancel = () => { ++revision; active?.abort(); active = null }
  return {
    cancel,
    async read(load: (signal: AbortSignal) => Promise<T>, publish: (state: RecoveringReadState<T>) => void) {
      cancel()
      const mine = revision
      const controller = new AbortController()
      active = controller
      const current = () => mine === revision && !controller.signal.aborted
      try {
        for (let attempt = 1; current(); attempt++) {
          publish({ status: 'loading', attempt, total: delays.length + 1 })
          const attemptController = new AbortController()
          const abortAttempt = () => attemptController.abort()
          controller.signal.addEventListener('abort', abortAttempt, { once: true })
          try {
            const value = await load(attemptController.signal)
            if (current()) publish({ status: 'ready', value })
            return
          } catch (error) {
            if (!current()) return
            abortAttempt()
            const transient = isTransientReadFailure(error)
            if (!transient || attempt > delays.length) {
              publish({ status: 'error', error, transient, attempts: attempt })
              return
            }
            const delay = delays[attempt - 1]
            publish({ status: 'retrying', attempt, total: delays.length + 1, delay })
            await wait(delay, controller.signal)
          } finally {
            controller.signal.removeEventListener('abort', abortAttempt)
            abortAttempt()
          }
        }
      } finally {
        if (active === controller) active = null
      }
    },
  }
}
