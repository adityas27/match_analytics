export function RequestState({ loading, error, empty, children }) {
  if (loading) {
    return (
      <div className="request-state" role="status">
        <span className="loader" />
        <p>Loading match data</p>
      </div>
    )
  }

  if (error) {
    return (
      <div className="request-state request-error" role="alert">
        <span className="state-kicker">DATA UNAVAILABLE</span>
        <h2>We could not load this view.</h2>
        <p>{error}</p>
        <p className="state-hint">
          Check that Django is running and that the dataset has been imported.
        </p>
      </div>
    )
  }

  if (empty) {
    return (
      <div className="request-state">
        <span className="state-kicker">NO DATA FOUND</span>
        <h2>There are no records to show yet.</h2>
        <p>Import the relevant StatsBomb dataset, then refresh this page.</p>
      </div>
    )
  }

  return children
}

export function Pagination({ data, page, onPageChange }) {
  if (!data || (!data.previous && !data.next)) return null

  return (
    <div className="pagination">
      <button
        type="button"
        className="button button-muted"
        disabled={!data.previous}
        onClick={() => onPageChange(page - 1)}
      >
        Previous
      </button>
      <span>Page {page} / {Math.max(1, Math.ceil(data.count / 20))}</span>
      <button
        type="button"
        className="button button-muted"
        disabled={!data.next}
        onClick={() => onPageChange(page + 1)}
      >
        Next
      </button>
    </div>
  )
}
