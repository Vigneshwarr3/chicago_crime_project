export function StatusMessage({ error, what }: { error?: string; what: string }) {
  if (error) {
    return (
      <p className="status status-error" role="alert">
        Couldn’t load {what} ({error}). Is the backend running on port 8000?
      </p>
    )
  }
  return <p className="status">Loading {what}…</p>
}
