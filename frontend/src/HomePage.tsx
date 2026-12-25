import { useQuery } from '@tanstack/react-query'
import { getHealth } from './api'

export function HomePage() {
  const health = useQuery({ queryKey: ['health'], queryFn: getHealth })

  let message = 'Checking API…'
  if (health.isError) message = 'API is down'
  if (health.isSuccess) message = 'API is up'

  return (
    <main className="grid min-h-screen place-items-center">
      <p role="status">{message}</p>
    </main>
  )
}
