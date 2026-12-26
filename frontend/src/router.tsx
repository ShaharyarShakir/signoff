import { createRootRoute, createRoute, createRouter } from '@tanstack/react-router'
import { ChatPage } from './ChatPage'

const rootRoute = createRootRoute()

const chatRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: ChatPage,
})

export const router = createRouter({ routeTree: rootRoute.addChildren([chatRoute]) })

// Gives links and hooks type-safe knowledge of the routes above.
declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
