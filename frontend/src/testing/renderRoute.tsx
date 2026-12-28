import { render } from "@testing-library/react";
import { Provider } from "react-redux";
import { createMemoryRouter, RouterProvider } from "react-router";
import type { RouteObject } from "react-router";
import { store } from "@/redux/config/store";
import { framePages, shellPages } from "@/routes/Routes";

const locationPath = () => window.location.pathname + window.location.search;

/**
 * Render `routes` through a memory router, starting at the path of `window.location`. The tests
 * drive and read the URL through the window, so the two are kept in step: a `popstate` navigates
 * the router; a router navigation writes the URL (push or replace, as the router did).
 */
export function renderRoutes(routes: RouteObject[]) {
  const router = createMemoryRouter(routes, {
    initialEntries: [locationPath()],
  });
  const fromWindow = () => {
    const to = locationPath();
    const { pathname, search } = router.state.location;
    if (to !== pathname + search) {
      void router.navigate(to);
    }
  };
  const unsubscribe = router.subscribe((state) => {
    const to = state.location.pathname + state.location.search;
    if (to === locationPath()) {
      return;
    }
    if (state.historyAction === "REPLACE") {
      window.history.replaceState(null, "", to);
    } else {
      window.history.pushState(null, "", to);
    }
  });
  window.addEventListener("popstate", fromWindow);
  const result = render(
    <Provider store={store}>
      <RouterProvider router={router} />
    </Provider>
  );
  const unmount = result.unmount;
  result.unmount = () => {
    window.removeEventListener("popstate", fromWindow);
    unsubscribe();
    unmount();
  };
  return Object.assign(result, { router });
}

/** The project workbench:the frame pages of the real route table (`Routes.tsx`). */
export function renderApp() {
  return renderRoutes(framePages);
}

/** The tab strip and Home: the shell pages of the real route table. */
export function renderShell() {
  return renderRoutes(shellPages);
}
