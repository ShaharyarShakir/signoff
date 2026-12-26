import { createRootRoute, createRoute, createRouter } from '@tanstack/react-router'
import { ShopPage } from './ShopPage'

const rootRoute = createRootRoute()

const shopRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: ShopPage,
})

export const router = createRouter({ routeTree: rootRoute.addChildren([shopRoute]) })

// Gives links and hooks type-safe knowledge of the routes above.
declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
