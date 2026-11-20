import { useEffect, useState } from 'react'

interface ApiState<T> {
  data?: T
  // The URL `data` came from, so callers can tell stale data from fresh.
  dataUrl?: string
  error?: string
  loading: boolean
}

// Fetches `url` whenever it changes; pass null to skip. Keeps the previous
// data while a new request is in flight so panels dim instead of blanking.
export function useApi<T>(url: string | null): ApiState<T> {
  const [state, setState] = useState<ApiState<T>>({ loading: url !== null })

  useEffect(() => {
    if (url === null) return
    const controller = new AbortController()
    setState((prev) => ({ ...prev, loading: true, error: undefined }))

    fetch(url, { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
        return res.json() as Promise<T>
      })
      .then((data) => setState({ data, dataUrl: url, loading: false }))
      .catch((err: Error) => {
        if (err.name === 'AbortError') return
        setState((prev) => ({ ...prev, error: err.message, loading: false }))
      })

    return () => controller.abort()
  }, [url])

  return state
}
