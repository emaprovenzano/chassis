// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { render } from "@/testing/render";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ProjectCard } from "@/globals/ts/types/ResInterfaces";
import { apiGet } from "@/api/config/apiClient";
import ProjectSwitcher from "@/components/project/projectSwitcher/ProjectSwitcher";
import ProjectsHome from "@/components/project/projectsHome/ProjectsHome";
import { renderShell } from "@/testing/renderRoute";
import { buildProjectSource } from "@/services/ProjectsService";
import { setLanguage } from "@/libs/lang/i18n";
import { resetProjectId } from "@/services/RouteService";
import { pickOption, selectText } from "@/testing/select";
import { tabTitle } from "@/utils/TabTitleUtils";

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const ALPHA: ProjectCard = {
  id: "alpha-111111",
  name: "alpha",
  path: "/w/alpha",
  available: true,
  running: 2,
  needs_you: 1,
  last_activity: "2026-10-24T10:00:00+00:00",
  top_todo: { id: "first", title: "Do the first thing", priority: 1 },
  dirty: true,
  color: "#aa00ff",
};
const BETA: ProjectCard = {
  id: "beta-222222",
  name: "beta",
  path: "/w/beta",
  available: true,
};
const GONE: ProjectCard = {
  id: "gone-333333",
  name: "gone",
  path: "/w/gone",
  available: false,
};

let appLanguage: string | null = "en";
let dialogAvailable = true;
let calls: { url: string; method: string; body: unknown }[];
let projects: ProjectCard[];
let opened: { url: string; target: string }[];

beforeEach(() => {
  calls = [];
  projects = [ALPHA, BETA, GONE];
  appLanguage = "en";
  dialogAvailable = true;
  opened = [];
  window.history.pushState(null, "", "/");
  resetProjectId();
  vi.stubGlobal("open", (url: string, target: string) => {
    opened.push({ url, target });
    return { focus: vi.fn() };
  });
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method, body });
      if (url === "/api/health") return Promise.resolve(json({ status: "ok" }));
      if (url === "/api/projects" && method === "GET")
        return Promise.resolve(json(projects));
      if (url === "/api/app-settings") {
        if (method === "PUT")
          appLanguage = (body as { language?: string }).language ?? appLanguage;
        return Promise.resolve(
          json({ language: appLanguage, user_name: "Ada" })
        );
      }
      if (url === "/api/folder-dialog") {
        return Promise.resolve(
          json(
            method === "POST"
              ? { available: true, path: "/w/picked" }
              : { available: dialogAvailable }
          )
        );
      }
      if (url === "/api/memory-backup") {
        return Promise.resolve(
          json({
            backup: "",
            backup_dir: "",
            export_name: "",
            stores: [],
            registered: [],
            restorable: [],
          })
        );
      }
      if (url === "/api/projects/suggestions")
        return Promise.resolve(json(["/w/used-before"]));
      if (url === "/api/projects/init-plan") {
        return Promise.resolve(
          json({
            root: "/w/new",
            meta: "/w/new/.demo-notes",
            repair: false,
            broad: false,
            warnings: [],
            steps: [{ action: "create", path: ".chassis/root.toml", note: "" }],
            changes: 1,
            needs_conventions: true,
            defaults_git: { merge: "squash" },
            suggested_checks: [{ repo: "api", cmd: "uv run pytest -q" }],
          })
        );
      }
      if (url === "/api/projects" && method === "POST") {
        return Promise.resolve(
          json(
            { id: "new-444444", name: "new", path: "/w/new", available: true },
            201
          )
        );
      }
      return Promise.resolve(json({ status: "ok" }));
    })
  );
});

afterEach(() => {
  void setLanguage("en");
  cleanup();
  vi.unstubAllGlobals();
  window.history.pushState(null, "", "/");
  resetProjectId();
});

describe("ProjectsHome", () => {
  it("shows a card per project with its facts", async () => {
    render(<ProjectsHome />);

    const card = (await screen.findByText("alpha")).closest(
      "li"
    ) as HTMLElement;
    expect(within(card).getByText("/w/alpha")).toBeTruthy();
    expect(within(card).getByText("2 running")).toBeTruthy();
    expect(within(card).getByText("1 need you")).toBeTruthy();
    expect(within(card).queryByText("Do the first thing")).toBeNull();
    expect(within(card).getByText("Uncommitted changes")).toBeTruthy();
    expect(card.querySelector("[style]")).toBeNull();
  });

  it("opens a project as a tab of the shell, never a browser window", async () => {
    render(<ProjectsHome />);
    fireEvent.click(
      (await screen.findByText("alpha")).closest("button") as HTMLElement
    );
    expect(window.location.pathname + window.location.search).toBe(
      "/p/alpha-111111"
    );
    expect(opened).toEqual([]);
  });

  it("offers Remove and Locate for a missing folder, and never drops it silently", async () => {
    render(<ProjectsHome />);
    const card = (await screen.findByText("gone")).closest("li") as HTMLElement;
    expect(within(card).queryByRole("button", { name: /gone/ })).toBeNull();

    fireEvent.click(within(card).getByRole("button", { name: "Locate" }));
    fireEvent.change(within(card).getByLabelText("New path"), {
      target: { value: "/w/moved" },
    });
    fireEvent.click(within(card).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) => c.method === "PATCH" && c.url === "/api/projects/gone-333333"
        )
      ).toBe(true)
    );
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({
      path: "/w/moved",
    });

    fireEvent.click(within(card).getByRole("button", { name: "Remove" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false); // asks first, in a modal
    const dialog = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove" }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) => c.method === "DELETE" && c.url === "/api/projects/gone-333333"
        )
      ).toBe(true)
    );
  });

  it("fills the new path of a missing folder from the native dialog", async () => {
    render(<ProjectsHome />);
    const card = (await screen.findByText("gone")).closest("li") as HTMLElement;
    fireEvent.click(within(card).getByRole("button", { name: "Locate" }));
    fireEvent.click(
      await within(card).findByRole("button", { name: /Choose folder/ })
    );
    await waitFor(() =>
      expect(
        (within(card).getByLabelText("New path") as HTMLInputElement).value
      ).toBe("/w/picked")
    );

    fireEvent.click(within(card).getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({
        path: "/w/picked",
      })
    );
  });

  it("offers the native dialog only when this machine has one", async () => {
    dialogAvailable = false;
    render(<ProjectsHome />);
    const card = (await screen.findByText("gone")).closest("li") as HTMLElement;
    fireEvent.click(within(card).getByRole("button", { name: "Locate" }));
    await waitFor(() =>
      expect(
        calls.some((c) => c.url === "/api/folder-dialog" && c.method === "GET")
      ).toBe(true)
    );

    expect(
      within(card).queryByRole("button", { name: /Choose folder/ })
    ).toBeNull();
  });

  it("removes an available project from its menu, after saying nothing is deleted", async () => {
    const removed: string[] = [];
    const listener = (event: Event) =>
      removed.push((event as CustomEvent<string>).detail);
    window.addEventListener("chassis:project-removed", listener);
    render(<ProjectsHome />);
    const card = (await screen.findByText("alpha")).closest(
      "li"
    ) as HTMLElement;
    fireEvent.click(within(card).getByRole("button", { name: "Project menu" }));
    fireEvent.click(
      screen.getByRole("menuitem", { name: /Remove from chassis/ })
    );
    const dialog = await screen.findByRole("alertdialog");
    expect(
      within(dialog).getByText(
        /Your files and the .chassis folder are not deleted/
      )
    ).toBeTruthy();
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove" }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) => c.method === "DELETE" && c.url === "/api/projects/alpha-111111"
        )
      ).toBe(true)
    );
    await waitFor(() => expect(removed).toEqual(["alpha-111111"]));
    window.removeEventListener("chassis:project-removed", listener);
  });

  it("adds a project step by step: folder, plan, options, confirm, result", async () => {
    render(<ProjectsHome />);
    fireEvent.click(await screen.findByRole("button", { name: /Add project/ }));
    fireEvent.click(
      await screen.findByRole("button", { name: /\/w\/used-before/ })
    );
    expect(
      (screen.getByLabelText("Project folder") as HTMLInputElement).value
    ).toBe("/w/used-before");

    // step 1: the folder check answered
    expect(
      await screen.findByText(
        /is inside the git repo new: the project will be new/
      )
    ).toBeTruthy();
    expect(
      calls.find((c) => c.url === "/api/projects/init-plan")?.body
    ).toMatchObject({ path: "/w/used-before" });

    // nothing to decide: step 2 is the rules, of 3 steps in all
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("Verification commands")).toBeTruthy();
    expect(screen.getByText("Step 2 of 4")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    // the trust step: every new project is asked
    expect(screen.getByText("Step 3 of 4")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Trust" }));
    // the confirm step: the plan as a tree, once, with the rules chosen and the docs link
    expect(screen.getByText("Confirm")).toBeTruthy();
    expect(screen.getByText("root.toml")).toBeTruthy();
    expect(screen.getByText(/Merge: One commit per branch/)).toBeTruthy();
    expect(
      screen.getByRole("link", { name: "More details" }).getAttribute("href")
    ).toContain("backend/README.md#memory-settings-and-instructions");
    expect(
      calls.some((c) => c.method === "POST" && c.url === "/api/projects")
    ).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Apply and add" }));
    expect(await screen.findByText("new is ready")).toBeTruthy();
    expect(screen.getByText(/security prompts/)).toBeTruthy();
    expect(opened).toEqual([]);

    fireEvent.click(screen.getByRole("button", { name: "Open project" }));
    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe(
        "/p/new-444444"
      )
    );
  });

  it("adds a copied folder only with a name of its own, sent with the add", async () => {
    render(<ProjectsHome />);
    fireEvent.click(await screen.findByRole("button", { name: /Add project/ }));
    const fetchMock = vi.mocked(fetch);
    const answer = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation((input, init) => {
      if (String(input) === "/api/projects/init-plan") {
        return Promise.resolve(
          json({
            root: "/w/used-before",
            meta: "/w/used-before/.chassis",
            repair: true,
            broad: false,
            warnings: [],
            steps: [],
            changes: 0,
            needs_conventions: false,
            already_registered: null,
            copy_of: { id: "alpha-111111", name: "alpha" },
          })
        );
      }
      return answer(input, init);
    });
    fireEvent.click(
      await screen.findByRole("button", { name: /\/w\/used-before/ })
    );
    const next = (await screen.findByRole("button", {
      name: "Next",
    })) as HTMLButtonElement;
    await waitFor(() => expect(next.disabled).toBe(false));
    fireEvent.click(next);
    fireEvent.click(await screen.findByRole("button", { name: "Trust" }));
    expect(screen.getByText("Confirm")).toBeTruthy();
    expect(screen.getByText(/already exists with this memory/)).toBeTruthy();

    // The copy keeps a name of its own, prefilled with the folder's: "alpha" is taken.
    const name = screen.getByLabelText("Project name") as HTMLInputElement;
    expect(name.value).toBe("used-before");
    fireEvent.change(name, { target: { value: "alpha" } });
    expect(
      screen.getByText("This name belongs to another project.")
    ).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "Add" }) as HTMLButtonElement)
        .disabled
    ).toBe(true);

    fireEvent.change(name, { target: { value: "used-again" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() =>
      expect(
        calls.find((c) => c.method === "POST" && c.url === "/api/projects")
          ?.body
      ).toMatchObject({
        name: "used-again",
        copy_confirmed: true,
        trusted: true,
      })
    );
  });

  it("offers git init for a folder with no git, only on the explicit action", async () => {
    render(<ProjectsHome />);
    fireEvent.click(await screen.findByRole("button", { name: /Add project/ }));
    const initPlan = () =>
      calls.filter((c) => c.url === "/api/projects/init-plan");
    const fetchMock = vi.mocked(fetch);
    const answer = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation((input, init) => {
      const body = init?.body ? JSON.parse(String(init.body)) : {};
      if (String(input) === "/api/projects/init-plan" && !body.new_repo) {
        calls.push({ url: String(input), method: "POST", body });
        return Promise.resolve(
          json(
            { detail: "/w/fresh is not a git repo and holds no git repos" },
            409
          )
        );
      }
      return answer(input, init);
    });

    fireEvent.change(await screen.findByLabelText("Project folder"), {
      target: { value: "/w/fresh" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    // one notice with the action, not the raw refusal; Next waits for a valid plan
    expect(
      await screen.findByText("This folder is not a git repo.")
    ).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(
      (screen.getByRole("button", { name: "Next" }) as HTMLButtonElement)
        .disabled
    ).toBe(true);
    fireEvent.click(
      screen.getByRole("button", { name: "Initialise git here" })
    );

    await screen.findByText(/New git repo: chassis creates it/);
    expect(
      initPlan().map((c) => (c.body as { new_repo: boolean }).new_repo)
    ).toEqual([false, true]);
  });

  it("says in one notice what will happen to the folder: a repo found, or a project already set up", async () => {
    render(<ProjectsHome />);
    fireEvent.click(await screen.findByRole("button", { name: /Add project/ }));
    const fetchMock = vi.mocked(fetch);
    const answer = fetchMock.getMockImplementation()!;
    let repair = false;
    fetchMock.mockImplementation((input, init) =>
      String(input) === "/api/projects/init-plan"
        ? Promise.resolve(
            json({
              root: "/w/same",
              meta: "/w/same/.chassis",
              repair,
              broad: false,
              warnings: [],
              steps: [],
              changes: 0,
              needs_conventions: false,
            })
          )
        : answer(input, init)
    );
    const input = await screen.findByLabelText("Project folder");
    fireEvent.change(input, { target: { value: "/w/same" } });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    expect(
      await screen.findByText(
        "Git repo found: chassis adds .chassis/ (memory and context) in /w/same"
      )
    ).toBeTruthy();
    repair = true;
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    expect(
      await screen.findByText(
        "Already set up with chassis: it is added to the list; anything missing is restored"
      )
    ).toBeTruthy();
  });

  it("a repo next to others is the project: no question, the plan goes straight on", async () => {
    render(<ProjectsHome />);
    fireEvent.click(await screen.findByRole("button", { name: /Add project/ }));
    const fetchMock = vi.mocked(fetch);
    const answer = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation((input, init) =>
      String(input) === "/api/projects/init-plan"
        ? Promise.resolve(
            json({
              root: "/w/ws/api",
              meta: "/w/ws/api/.chassis",
              repair: false,
              broad: false,
              warnings: [],
              steps: [],
              changes: 0,
              needs_conventions: false,
            })
          )
        : answer(input, init)
    );
    fireEvent.change(await screen.findByLabelText("Project folder"), {
      target: { value: "/w/ws/api/src" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    expect(
      await screen.findByText(
        /api\/src is inside the git repo api: the project will be api/
      )
    ).toBeTruthy();
    await waitFor(() =>
      expect(
        (screen.getByRole("button", { name: "Next" }) as HTMLButtonElement)
          .disabled
      ).toBe(false)
    );
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.click(await screen.findByRole("button", { name: "Trust" }));
    expect(await screen.findByRole("button", { name: "Add" })).toBeTruthy();
    expect(screen.queryByText(/holds 2 git repos/)).toBeNull();
  });

  it("keeps a decision step only when there is something to decide, and shows folders before files", async () => {
    render(<ProjectsHome />);
    fireEvent.click(await screen.findByRole("button", { name: /Add project/ }));
    const fetchMock = vi.mocked(fetch);
    const answer = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation((input, init) =>
      String(input) === "/api/projects/init-plan"
        ? Promise.resolve(
            json({
              root: "/w/new",
              meta: "/w/new/.chassis",
              repair: false,
              broad: true,
              warnings: [
                {
                  code: "broad",
                  params: { path: "/w/code", count: 12, limit: 10 },
                  text: "Two repos found",
                },
              ],
              steps: [
                { action: "add", path: ".mcp.json", note: "chassis-mem" },
                {
                  action: "create",
                  path: ".chassis/instructions.md",
                  note: "",
                },
                { action: "keep", path: "CLAUDE.md", note: "" },
              ],
              changes: 2,
              needs_conventions: false,
            })
          )
        : answer(input, init)
    );
    fireEvent.change(await screen.findByLabelText("Project folder"), {
      target: { value: "/w/new" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await waitFor(() =>
      expect(
        (screen.getByRole("button", { name: "Next" }) as HTMLButtonElement)
          .disabled
      ).toBe(false)
    );
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByText(/\/w\/code holds 12 git repos \(more than 10\)/)
    ).toBeTruthy();
    expect(screen.getByText("Step 2 of 4")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("Step 3 of 4")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Trust" }));
    expect(screen.getByText("Step 4 of 4")).toBeTruthy();
    // the description alone for a creation; the verb only for a change to something that exists
    expect(screen.queryByText(/Creates:|Adds to:/)).toBeNull();
    expect(
      screen.getByText(
        /Lets Claude Code use the chassis memory tools\. \(added to the existing file\)/
      )
    ).toBeTruthy();
    const names = [...document.querySelectorAll(".add-tree code")].map(
      (node) => node.textContent
    );
    // the folder first, then the file; a kept file is not written, so it is not listed
    expect(names).toEqual([".chassis/", "instructions.md", ".mcp.json"]);
  });

  it("keeps Next disabled until the folder is checked, and again after an edit", async () => {
    render(<ProjectsHome />);
    fireEvent.click(await screen.findByRole("button", { name: /Add project/ }));
    const next = () =>
      screen.getByRole("button", { name: "Next" }) as HTMLButtonElement;
    const input = await screen.findByLabelText("Project folder");
    expect(next().disabled).toBe(true);
    fireEvent.change(input, { target: { value: "/w/new" } });
    expect(next().disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await waitFor(() => expect(next().disabled).toBe(false));
    fireEvent.change(input, { target: { value: "/w/new2" } });
    expect(next().disabled).toBe(true);
  });

  it("goes back to the folder step without losing the path", async () => {
    render(<ProjectsHome />);
    fireEvent.click(await screen.findByRole("button", { name: /Add project/ }));
    fireEvent.change(await screen.findByLabelText("Project folder"), {
      target: { value: "/w/new" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await waitFor(() =>
      expect(
        (screen.getByRole("button", { name: "Next" }) as HTMLButtonElement)
          .disabled
      ).toBe(false)
    );
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByText("Verification commands");

    fireEvent.click(screen.getByRole("button", { name: "Back" }));

    expect(
      (screen.getByLabelText("Project folder") as HTMLInputElement).value
    ).toBe("/w/new");
  });

  it("chooses the folder with the native dialog", async () => {
    render(<ProjectsHome />);
    fireEvent.click(await screen.findByRole("button", { name: /Add project/ }));
    fireEvent.click(
      await screen.findByRole("button", { name: /Choose folder/ })
    );
    await waitFor(() =>
      expect(
        (screen.getByLabelText("Project folder") as HTMLInputElement).value
      ).toBe("/w/picked")
    );
    expect(
      calls.find((c) => c.url === "/api/projects/init-plan")?.body
    ).toMatchObject({ path: "/w/picked" });
  });

  it("shows a live example of the branch pattern", async () => {
    render(<ProjectsHome />);
    fireEvent.click(await screen.findByRole("button", { name: /Add project/ }));
    fireEvent.click(
      await screen.findByRole("button", { name: /\/w\/used-before/ })
    );
    fireEvent.click(await screen.findByRole("button", { name: "Next" }));
    await screen.findByText("Verification commands");
    pickOption("Branch names", "feat/{slug}");
    await screen.findByText("feat/login-form");
  });

  it("opens the add form on /add", async () => {
    window.history.pushState(null, "", "/add");
    renderShell(); // the route decides, not the component
    expect(await screen.findByLabelText("Project folder")).toBeTruthy();
  });
});

describe("ProjectSwitcher", () => {
  const live = { "beta-222222": { running: 0, needs_you: 3 } };

  function renderSwitcher() {
    render(
      <ProjectSwitcher current="alpha-111111" projects={projects} live={live}>
        <span>chassis</span>
      </ProjectSwitcher>
    );
  }

  it("shows the waiting count of the other projects on the brand and in the menu", () => {
    renderSwitcher();
    expect(screen.getByLabelText("3 waiting in other projects")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /chassis/ }));
    const item = screen.getByRole("menuitem", { name: /beta/ });
    expect(within(item).getByLabelText("3 need you")).toBeTruthy();
    expect(
      screen.getByRole("menuitem", { name: /gone/ }).hasAttribute("disabled")
    ).toBe(true);
    expect(screen.getByRole("menuitem", { name: "All projects" })).toBeTruthy();
  });

  it("filters by name and opens the choice as a tab", () => {
    renderSwitcher();
    fireEvent.click(screen.getByRole("button", { name: /chassis/ }));
    fireEvent.change(screen.getByLabelText("Search projects"), {
      target: { value: "bet" },
    });
    expect(screen.queryByRole("menuitem", { name: /alpha/ })).toBeNull();
    fireEvent.click(screen.getByRole("menuitem", { name: /beta/ }));
    expect(window.location.pathname + window.location.search).toBe(
      "/p/beta-222222"
    );
    expect(opened).toEqual([]);
  });
});

describe("project plumbing", () => {
  it("names the tab with the count of sessions waiting anywhere", () => {
    expect(tabTitle("alpha", 0)).toBe("chassis · alpha");
    expect(tabTitle("alpha", 2)).toBe("(2) chassis · alpha");
    expect(tabTitle(null, 1)).toBe("(1) chassis");
  });

  it("offers the other available projects to the quick palette", () => {
    const source = buildProjectSource(
      projects,
      { "beta-222222": { running: 0, needs_you: 2 } },
      "alpha-111111"
    );
    expect(source.items.map((item) => item.title)).toEqual(["beta"]);
    expect(source.items[0].subtitle).toContain("2 need you");
    source.items[0].onOpen?.();
    expect(window.location.pathname + window.location.search).toBe(
      "/p/beta-222222"
    );
  });

  it("sends every project call through /api/p/<id> inside a project tab", async () => {
    window.history.pushState(null, "", "/p/alpha-111111/s/x");
    resetProjectId();
    await apiGet("/api/runs");
    await apiGet("/api/me");
    const urls = calls.map((c) => c.url);
    expect(urls).toContain("/api/p/alpha-111111/runs");
    expect(urls).toContain("/api/me");
  });
});

describe("git conventions when adding a project", () => {
  it("offers the defaults and the suggested checks, and sends what the user kept", async () => {
    window.history.pushState(null, "", "/add");
    renderShell();
    fireEvent.change(await screen.findByLabelText("Project folder"), {
      target: { value: "/w/new" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await waitFor(() =>
      expect(
        (screen.getByRole("button", { name: "Next" }) as HTMLButtonElement)
          .disabled
      ).toBe(false)
    );
    fireEvent.click(screen.getByRole("button", { name: "Next" }));

    await waitFor(() =>
      expect(selectText("Merge")).toBe("One commit per branch · squash")
    );
    expect((screen.getByLabelText("Command") as HTMLInputElement).value).toBe(
      "uv run pytest -q"
    );
    pickOption("Branch names", "feat/{slug}");
    fireEvent.change(screen.getByLabelText("Command"), {
      target: { value: "make test" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.click(screen.getByRole("button", { name: "Trust" }));
    fireEvent.click(screen.getByRole("button", { name: "Apply and add" }));

    await waitFor(() =>
      expect(
        calls.some((c) => c.method === "POST" && c.url === "/api/projects")
      ).toBe(true)
    );
    expect(
      calls.find((c) => c.method === "POST" && c.url === "/api/projects")?.body
    ).toMatchObject({
      path: "/w/new",
      git: { merge: "squash", branch_pattern: "feat/{slug}" },
      checks: [{ repo: "api", cmd: "make test" }],
      trusted: true,
    });
  });
});

describe("first run", () => {
  it("shows no welcome card on Home: the onboarding of the shell covers the first run", async () => {
    appLanguage = null;
    render(<ProjectsHome />);
    await screen.findByText("alpha");
    expect(screen.queryByText("Welcome to chassis")).toBeNull();
  });
});

describe("navbar proposals badge", () => {
  it("shows the count and opens the queue when clicked", async () => {
    const { default: TopBar } =
      await import("@/components/globals/topBar/TopBar");
    const open = vi.fn();
    render(
      <TopBar
        projectName="alpha"
        status="online"
        onOpenSearch={vi.fn()}
        proposals={3}
        onOpenProposals={open}
      />
    );
    fireEvent.click(
      screen.getByRole("button", { name: "3 proposals for your memory" })
    );
    expect(open).toHaveBeenCalled();
    cleanup();
    render(
      <TopBar
        projectName="alpha"
        status="online"
        onOpenSearch={vi.fn()}
        proposals={0}
        onOpenProposals={open}
      />
    );
    expect(screen.queryByRole("button", { name: /proposals/ })).toBeNull();
  });
});

describe("home card menus", () => {
  function cardMenu(name: string): HTMLElement {
    const card = screen.getByText(name).closest("li") as HTMLElement;
    fireEvent.click(within(card).getByRole("button", { name: "Project menu" }));
    return card;
  }

  it("keeps only one menu open and closes it on an outside click", async () => {
    render(<ProjectsHome />);
    await screen.findByText("alpha");

    cardMenu("alpha");
    expect(screen.getAllByRole("menu")).toHaveLength(1);
    cardMenu("beta");
    expect(screen.getAllByRole("menu")).toHaveLength(1);

    fireEvent.mouseDown(document.body);
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
  });

  it("closes the menu on Esc", async () => {
    render(<ProjectsHome />);
    await screen.findByText("alpha");
    cardMenu("alpha");
    expect(screen.getByRole("menu")).toBeTruthy();

    fireEvent.keyDown(document, { key: "Escape" });

    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
  });

  it("opens a project in a browser tab, and in an app window when installed", async () => {
    render(<ProjectsHome />);
    await screen.findByText("alpha");

    cardMenu("alpha");
    fireEvent.click(
      screen.getByRole("menuitem", { name: "Open in new window" })
    );
    expect(opened).toEqual([
      {
        url: `${window.location.origin}/p/alpha-111111?solo=1`,
        target: "_blank",
      },
    ]);

    const real = window.matchMedia;
    window.matchMedia = ((query: string) => ({
      matches: query.includes("display-mode: standalone"),
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })) as unknown as typeof window.matchMedia;
    try {
      opened.length = 0;
      cardMenu("beta");
      fireEvent.click(
        screen.getByRole("menuitem", { name: "Open in new window" })
      );
      expect(opened).toHaveLength(1);
      expect(opened[0].url).toBe(
        `${window.location.origin}/p/beta-222222?solo=1`
      );
      expect(opened[0].target).not.toBe("_blank"); // a named target: another app window
      expect(opened[0].target).toContain("beta-222222");
    } finally {
      window.matchMedia = real;
    }
  });
});
