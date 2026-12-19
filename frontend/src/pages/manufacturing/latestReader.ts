export type ReadState<T> = {status: 'loading'} | {status: 'ready'; value: T} | {status: 'error'; error: unknown}

/** A newer read or closed view invalidates both success and failure of older reads. */
export function createLatestReader<T>() {
  let revision = 0
  return {
    cancel() { ++revision },
    async read(load: () => Promise<T>, publish: (state: ReadState<T>) => void) {
      const mine = ++revision
      publish({status: 'loading'})
      try {
        const value = await load()
        if (mine === revision) publish({status: 'ready', value})
      } catch (error) {
        if (mine === revision) publish({status: 'error', error})
      }
    },
  }
}
