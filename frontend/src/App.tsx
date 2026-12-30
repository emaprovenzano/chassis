import { useEffect } from "react";
import { Outlet, useNavigate } from "react-router";
import { ToastContainer } from "react-toastify";
import "react-toastify/dist/ReactToastify.css";
import { bindRouterNavigate } from "@/services/RouteService";
import { useTheme } from "@/hooks/useTheme";
import { hasFileDrag } from "@/utils/DragDropUtils";

/** Hand the router's `navigate` to the plain functions that are not components (route.ts). */
function RouterBridge() {
  const navigate = useNavigate();
  useEffect(() => {
    bindRouterNavigate((to, options) => navigate(to, options));
    return () => bindRouterNavigate(null);
  }, [navigate]);
  return null;
}

/** Root route: global effects and the place where the routed screen renders. */
export default function App() {
  // The saved theme, applied once for every document (the shell and each project frame).
  const { theme } = useTheme();
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  // A file dropped outside a composer does nothing: the page must never leave chassis for it.
  // A dragged text keeps dropping into its field.
  useEffect(() => {
    function block(event: DragEvent) {
      if (hasFileDrag(event.dataTransfer)) {
        event.preventDefault();
      }
    }
    window.addEventListener("dragover", block);
    window.addEventListener("drop", block);
    return () => {
      window.removeEventListener("dragover", block);
      window.removeEventListener("drop", block);
    };
  }, []);
  return (
    <>
      <RouterBridge />
      <Outlet />
      <ToastContainer
        position="bottom-right"
        toastClassName="toast-shell"
        closeButton={false}
        hideProgressBar
        newestOnTop
      />
    </>
  );
}
