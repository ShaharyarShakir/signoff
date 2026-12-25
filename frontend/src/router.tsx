import { createRootRoute, createRoute, createRouter } from '@tanstack/react-router'
import { HomePage } from './HomePage'

const rootRoute = createRootRoute()

const homeRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: HomePage,
})

export const router = createRouter({ routeTree: rootRoute.addChildren([homeRoute]) })

// Gives links and hooks type-safe knowledge of the routes above.
declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
