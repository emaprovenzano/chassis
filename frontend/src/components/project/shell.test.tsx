// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ProjectCard } from "@/globals/ts/types/ResInterfaces";
import { resetProjectId } from "@/services/RouteService";
import { renderShell } from "@/testing/renderRoute";
import { showWarnToast } from "@/utils/feedback/ToastUtils";
import { tabAction } from "@/utils/TabShortcutsUtils";

vi.mock("@/utils/feedback/ToastUtils", () => ({
  showErrorToast: vi.fn(),
  showWarnToast: vi.fn(),
  showSuccessToast: vi.fn(),
}));

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    headers: { "Content-Type": "application/json" },
  });
}

const ALPHA: ProjectCard = {
  id: "alpha-111111",
  name: "alpha",
  path: "/w/alpha",
  available: true,
  color: "#aa00ff",
};
const BETA: ProjectCard = {
  id: "beta-222222",
  name: "beta",
  path: "/w/beta",
  available: true,
  needs_you: 2,
};
let list: ProjectCard[];
let opened: string[];

beforeEach(() => {
  list = [ALPHA, BETA];
  opened = [];
  window.localStorage.clear();
  window.history.pushState(null, "", "/");
  resetProjectId();
  vi.stubGlobal("open", (url: string) => {
    opened.push(url);
    return null;
  });
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/projects") return Promise.resolve(json(list));
      if (url === "/api/app-settings")
        return Promise.resolve(json({ language: "en", user_name: "Ada" }));
      return Promise.resolve(json({ status: "ok" }));
    })
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.pushState(null, "", "/");
});

function frames(): HTMLIFrameElement[] {
  return Array.from(document.querySelectorAll("iframe"));
}

/**
 * A navigation the router sees. In a browser the URL changes through a link, the URL bar or
 * Back: the hash moves and the router is told (it listens to `popstate`).
 */
async function go(hash: string) {
  await act(async () => {
    window.history.pushState(null, "", hash);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
}

describe("Shell", () => {
  it("adds a tab and a frame the first time a project is shown, and keeps both", async () => {
    renderShell();
    expect(frames()).toHaveLength(0);

    await go("/p/alpha-111111");
    await go("/p/beta-222222");
    await go("/");

    const tabs = within(screen.getByRole("tablist"));
    expect(tabs.getAllByRole("tab").map((tab) => tab.textContent)).toEqual([
      "Home",
      "alpha",
      "beta2",
    ]);
    expect(frames().map((frame) => frame.hidden)).toEqual([true, true]); // both stay mounted
    await go("/p/alpha-111111");
    expect(frames().map((frame) => frame.hidden)).toEqual([false, true]);
    expect(frames()[0].getAttribute("src")).toBe("/p/alpha-111111");
    expect(opened).toEqual([]);
  });

  it("restores the open tabs on reload and the hash decides the active one", async () => {
    window.localStorage.setItem(
      "chassis.tabs",
      JSON.stringify(["alpha-111111", "beta-222222"])
    );
    window.history.pushState(null, "", "/p/beta-222222/todo");
    renderShell();

    expect(screen.getAllByRole("tab")).toHaveLength(3);
    expect(frames()).toHaveLength(1); // lazy: only the active project is mounted
    expect(frames()[0].getAttribute("src")).toBe("/p/beta-222222/todo");
    // the tab is named once the list has loaded, never by its id
    expect(
      (await screen.findByRole("tab", { name: /beta/ })).getAttribute(
        "aria-selected"
      )
    ).toBe("true");
  });

  it("puts every frame back on its own route after a reload", async () => {
    window.localStorage.setItem(
      "chassis.tabs",
      JSON.stringify(["alpha-111111", "beta-222222"])
    );
    window.localStorage.setItem(
      "chassis.tabPaths",
      JSON.stringify({
        "alpha-111111": "/s/20261025-100000-S-001",
        "beta-222222": "/file/a.md",
      })
    );
    window.history.pushState(
      null,
      "",
      "/p/alpha-111111/s/20261025-100000-S-001"
    );
    renderShell();
    expect(frames()[0].getAttribute("src")).toBe(
      "/p/alpha-111111/s/20261025-100000-S-001"
    );
    const beta = await screen.findByRole("tab", { name: /beta/ });
    await act(async () => {
      fireEvent.click(beta);
    });
    expect(frames()[1].getAttribute("src")).toBe("/p/beta-222222/file/a.md");
  });

  it("remembers the route a frame reports", async () => {
    renderShell();
    await go("/p/alpha-111111");
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          origin: window.location.origin,
          data: {
            chassis: true,
            t: "path",
            id: "alpha-111111",
            path: "/recap",
          },
        })
      );
    });
    await waitFor(() =>
      expect(
        JSON.parse(window.localStorage.getItem("chassis.tabPaths") ?? "{}")
      ).toEqual({
        "alpha-111111": "/recap",
      })
    );
  });

  it("closing the active tab activates its neighbour, and Home when none is left", async () => {
    renderShell();
    await go("/p/alpha-111111");
    await go("/p/beta-222222");

    fireEvent.click(screen.getAllByRole("button", { name: "Close tab" })[1]);
    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe(
        "/p/alpha-111111"
      )
    );
    fireEvent.click(screen.getByRole("button", { name: "Close tab" }));
    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe("/")
    );
    expect(frames()).toHaveLength(0);
    expect(
      JSON.parse(window.localStorage.getItem("chassis.tabs") ?? "[]")
    ).toEqual([]);
  });

  it("moves a tab with Alt+→ and keeps the order after a reload", async () => {
    renderShell();
    await go("/p/alpha-111111");
    await go("/p/beta-222222");

    const alpha = screen.getByRole("tab", { name: /alpha/ });
    fireEvent.keyDown(alpha, { key: "ArrowRight", altKey: true });

    await waitFor(() =>
      expect(
        within(screen.getByRole("tablist"))
          .getAllByRole("tab")
          .map((tab) => tab.textContent)
      ).toEqual(["Home", "beta2", "alpha"])
    );
    expect(
      JSON.parse(window.localStorage.getItem("chassis.tabs") ?? "[]")
    ).toEqual(["beta-222222", "alpha-111111"]);
  });

  it("closes the tab of a project that Home removed", async () => {
    renderShell();
    await go("/p/alpha-111111");
    await go("/");
    expect(screen.getAllByRole("tab")).toHaveLength(2);
    await act(async () => {
      window.dispatchEvent(
        new CustomEvent("chassis:project-removed", { detail: "alpha-111111" })
      );
    });
    expect(screen.getAllByRole("tab")).toHaveLength(1);
    expect(frames()).toHaveLength(0);
  });

  it("closes with a middle click", async () => {
    renderShell();
    await go("/p/alpha-111111");
    fireEvent(
      screen.getByRole("tab", { name: /alpha/ }).parentElement as HTMLElement,
      new MouseEvent("auxclick", { button: 1, bubbles: true })
    );
    await waitFor(() => expect(screen.getAllByRole("tab")).toHaveLength(1));
  });

  it("drops restored tabs of removed projects with a notice", async () => {
    window.localStorage.setItem(
      "chassis.tabs",
      JSON.stringify(["alpha-111111", "ghost-999999"])
    );
    renderShell();
    await waitFor(() =>
      expect(showWarnToast).toHaveBeenCalledWith(
        expect.stringContaining("ghost-999999")
      )
    );
    expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual([
      "Home",
      "alpha",
    ]);
  });

  it("opens a new window only from the tab menu", async () => {
    renderShell();
    await go("/p/alpha-111111");
    fireEvent.click(screen.getByRole("button", { name: "Tab menu" }));
    fireEvent.click(
      screen.getByRole("menuitem", { name: "Open in new window" })
    );
    expect(opened).toEqual([`${window.location.origin}/p/alpha-111111?solo=1`]);
  });

  it("switches with the keyboard without taking the browser shortcuts", async () => {
    const plain = new KeyboardEvent("keydown", {
      key: "w",
      code: "KeyW",
      ctrlKey: true,
    });
    expect(tabAction(plain)).toBeNull();
    expect(
      tabAction(
        new KeyboardEvent("keydown", {
          code: "Digit2",
          ctrlKey: true,
          altKey: true,
        })
      )
    ).toEqual({ kind: "goto", n: 2 });
    expect(
      tabAction(
        new KeyboardEvent("keydown", {
          code: "KeyW",
          altKey: true,
          shiftKey: true,
        })
      )
    ).toEqual({ kind: "close" });

    renderShell();
    await go("/p/alpha-111111");
    await go("/p/beta-222222");
    fireEvent.keyDown(window, { code: "Digit2", ctrlKey: true, altKey: true });
    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe(
        "/p/alpha-111111"
      )
    );
    fireEvent.keyDown(window, { code: "Digit1", altKey: true, shiftKey: true });
    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe("/")
    );
  });
});

describe("reload restores the tab route", () => {
  it("follows the URL: a project without a route opens the project home", async () => {
    window.localStorage.setItem(
      "chassis.tabs",
      JSON.stringify(["alpha-111111"])
    );
    window.localStorage.setItem(
      "chassis.tabPaths",
      JSON.stringify({ "alpha-111111": "/s/W-1" })
    );
    window.history.pushState(null, "", "/p/alpha-111111"); // the URL says "project home", so that is what opens
    renderShell();

    expect(frames()[0].getAttribute("src")).toBe("/p/alpha-111111");
  });

  it("lets a deep link in the URL win over the stored route", async () => {
    window.localStorage.setItem(
      "chassis.tabs",
      JSON.stringify(["alpha-111111"])
    );
    window.localStorage.setItem(
      "chassis.tabPaths",
      JSON.stringify({ "alpha-111111": "/s/OLD" })
    );
    window.history.pushState(null, "", "/p/alpha-111111/s/NEW");
    renderShell();

    expect(frames()[0].getAttribute("src")).toBe("/p/alpha-111111/s/NEW");
  });

  it("keeps a tab on its session when the project is opened without a route", async () => {
    window.localStorage.setItem(
      "chassis.tabs",
      JSON.stringify(["alpha-111111"])
    );
    window.localStorage.setItem(
      "chassis.tabPaths",
      JSON.stringify({ "alpha-111111": "/s/W-1" })
    );
    window.history.pushState(null, "", "/p/beta-222222");
    renderShell();

    // the palette (or the phone drawer) asks for the project, not for its home
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { chassis: true, t: "open", id: "alpha-111111" },
          origin: window.location.origin,
        })
      );
    });

    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe(
        "/p/alpha-111111/s/W-1"
      )
    );
  });
});

describe("tab badge counts what was read", () => {
  it("lets the frame clear the badge of a session the user already read", async () => {
    list = [{ ...ALPHA, needs_you: 2 }];
    window.history.pushState(null, "", "/p/alpha-111111");
    renderShell();

    expect(await screen.findByLabelText("2 need you")).toBeTruthy();

    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { chassis: true, t: "unread", id: "alpha-111111", count: 0 },
          origin: window.location.origin,
        })
      );
    });

    await waitFor(() =>
      expect(screen.queryByLabelText("2 need you")).toBeNull()
    );
  });
});

describe("project switcher in the tab strip", () => {
  it("opens another project from the strip, and the home from the strip too", async () => {
    renderShell();

    const strip = screen.getByRole("tablist", { name: "Open projects" });
    fireEvent.click(within(strip).getByRole("button", { name: /Projects/ }));
    const menu = await screen.findByRole("menu", { name: "Projects" });
    fireEvent.click(within(menu).getByRole("menuitem", { name: /beta/ }));

    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe(
        "/p/beta-222222"
      )
    );
  });
});

describe("tab menu", () => {
  it("closes on Esc and when another tab menu opens", async () => {
    window.localStorage.setItem(
      "chassis.tabs",
      JSON.stringify(["alpha-111111", "beta-222222"])
    );
    window.history.pushState(null, "", "/p/alpha-111111");
    renderShell();

    const tabs = within(screen.getByRole("tablist", { name: "Open projects" }));
    const menus = tabs.getAllByRole("button", { name: "Tab menu" });
    fireEvent.click(menus[0]);
    expect(screen.getAllByRole("menu")).toHaveLength(1);

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());

    fireEvent.click(menus[0]);
    fireEvent.click(menus[1]);
    expect(screen.getAllByRole("menu")).toHaveLength(1);
  });
});

describe("the frame reports its route", () => {
  it("updates the URL without adding a history entry", async () => {
    window.history.pushState(null, "", "/p/alpha-111111");
    renderShell();
    await screen.findByRole("tablist");
    const before = window.history.length;

    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            chassis: true,
            t: "path",
            id: "alpha-111111",
            path: "/s/W-1",
          },
          origin: window.location.origin,
        })
      );
    });

    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe(
        "/p/alpha-111111/s/W-1"
      )
    );
    expect(window.history.length).toBe(before); // replace, not push
  });
});

describe("the frame is not sent back", () => {
  it("posts no goto when the frame reports a route after a tab click", async () => {
    renderShell();
    await go("/p/alpha-111111");
    const posted: Array<{ t?: string; path?: string }> = [];
    const frame = frames()[0];
    const report = (path: string) =>
      act(async () => {
        window.dispatchEvent(
          new MessageEvent("message", {
            origin: window.location.origin,
            data: { chassis: true, t: "path", id: "alpha-111111", path },
          })
        );
      });
    await report("/"); // the frame says where it is, as a loaded frame does
    vi.spyOn(frame.contentWindow as Window, "postMessage").mockImplementation(
      (message: unknown) => {
        posted.push(message as { t?: string; path?: string });
      }
    );

    // Home, then the tab of alpha: the shell asks for alpha's route, the frame is already on it
    fireEvent.click(screen.getByRole("tab", { name: "Home" }));
    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe("/")
    );
    fireEvent.click(screen.getByRole("tab", { name: /alpha/ }));
    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe(
        "/p/alpha-111111"
      )
    );

    // the user opens a session in the frame, which reports the new route
    await report("/s/W-1");

    expect(posted.filter((message) => message.t === "goto")).toEqual([]);
    expect(window.location.pathname).toBe("/p/alpha-111111/s/W-1");
  });
});

describe("a frame is never reloaded by a route change", () => {
  it("keeps the src of a frame when the route changes", async () => {
    window.history.pushState(null, "", "/p/alpha-111111");
    renderShell();
    await screen.findByRole("tablist");
    const frame = frames()[0];
    expect(frame.getAttribute("src")).toBe("/p/alpha-111111");

    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          origin: window.location.origin,
          data: {
            chassis: true,
            t: "path",
            id: "alpha-111111",
            path: "/s/W-1",
          },
        })
      );
    });
    await waitFor(() =>
      expect(window.location.pathname).toBe("/p/alpha-111111/s/W-1")
    );
    expect(frames()[0]).toBe(frame);
    expect(frame.getAttribute("src")).toBe("/p/alpha-111111");

    fireEvent.click(screen.getByRole("tab", { name: "Home" }));
    fireEvent.click(screen.getByRole("tab", { name: /alpha/ }));
    await waitFor(() =>
      expect(window.location.pathname).toBe("/p/alpha-111111/s/W-1")
    );
    expect(frame.getAttribute("src")).toBe("/p/alpha-111111");
  });
});

describe("Back lands the frame once (G1 guard)", () => {
  it("posts one goto for a Back, and none when the frame then reports another route", async () => {
    window.history.pushState(null, "", "/p/alpha-111111/s/W-1");
    const { router } = renderShell();
    await screen.findByRole("tablist");
    const posted: Array<{ t?: string; path?: string }> = [];
    vi.spyOn(
      frames()[0].contentWindow as Window,
      "postMessage"
    ).mockImplementation((message: unknown) => {
      posted.push(message as { t?: string; path?: string });
    });
    const report = (path: string) =>
      act(async () => {
        window.dispatchEvent(
          new MessageEvent("message", {
            origin: window.location.origin,
            data: { chassis: true, t: "path", id: "alpha-111111", path },
          })
        );
      });
    await report("/s/W-1");
    fireEvent.click(screen.getByRole("tab", { name: "Home" }));
    await waitFor(() => expect(window.location.pathname).toBe("/"));
    await report("/s/W-2"); // the frame moved while Home was in front

    await act(async () => {
      await router.navigate(-1); // Back to W-1: the frame must follow
    });
    await waitFor(() =>
      expect(posted.filter((message) => message.t === "goto")).toEqual([
        { chassis: true, t: "goto", path: "/s/W-1" },
      ])
    );

    await report("/s/W-3"); // the user clicks inside the frame
    expect(posted.filter((message) => message.t === "goto")).toHaveLength(1);
    await waitFor(() =>
      expect(window.location.pathname).toBe("/p/alpha-111111/s/W-3")
    );
  });
});
