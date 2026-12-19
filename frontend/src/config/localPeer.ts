// Development peers live on the same Mac as the current page, including LAN access.
export function localPeerUrl(origin: string, port: number): string {
  const url = new URL(origin)
  url.port = String(port)
  url.pathname = '/'
  url.search = ''
  url.hash = ''
  return url.href
}
