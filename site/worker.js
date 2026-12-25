// Static assets are served straight from ./public. Only /media/* comes through here:
// iPhones refuse a video whose server ignores Range requests, and static assets do.
export default {
  async fetch(request, env) {
    const range = /^bytes=(\d*)-(\d*)$/.exec(request.headers.get('range') || '')
    const headers = new Headers(request.headers)
    headers.delete('range')
    const res = await env.ASSETS.fetch(new Request(request.url, { method: request.method, headers }))
    const out = new Headers(res.headers)
    if (res.status === 200) out.set('accept-ranges', 'bytes')
    if (res.status !== 200 || request.method !== 'GET' || !range || (!range[1] && !range[2])) return new Response(res.body, { status: res.status, headers: out })
    const file = await res.arrayBuffer(), size = file.byteLength
    const start = range[1] ? +range[1] : Math.max(0, size - +range[2])
    const end = range[1] && range[2] ? Math.min(+range[2], size - 1) : size - 1
    out.delete('content-length')
    if (start > end) {
      out.set('content-range', `bytes */${size}`)
      return new Response(null, { status: 416, headers: out })
    }
    out.set('content-range', `bytes ${start}-${end}/${size}`)
    return new Response(file.slice(start, end + 1), { status: 206, headers: out })
  },
}
