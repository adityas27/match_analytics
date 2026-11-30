import { useEffect, useState } from 'react'
import { fetchApi } from '../api.js'

export function useApi(path) {
  const [resource, setResource] = useState(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchApi(path, { signal: controller.signal })
      .then((data) => setResource({ path, data, error: '', loading: false }))
      .catch((error) => {
        if (error.name !== 'AbortError') {
          setResource({ path, data: null, error: error.message, loading: false })
        }
      })

    return () => controller.abort()
  }, [path])

  if (!resource || resource.path !== path) {
    return { data: null, error: '', loading: true }
  }
  return resource
}
