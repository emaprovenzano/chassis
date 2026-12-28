// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { useEffect } from "react";
import { act } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { HOME_LOCATION } from "@/utils/UrlStateUtils";
import { useAppNavigation } from "./useAppNavigation";

const navigate = vi.hoisted(() => vi.fn());

vi.mock("react-router", async (importOriginal) => ({
  ...(await importOriginal<typeof import("react-router")>()),
  useNavigate: () => navigate,
}));

type Navigation = ReturnType<typeof useAppNavigation>;

function Probe({ expose }: { expose: (nav: Navigation) => void }) {
  const nav = useAppNavigation(HOME_LOCATION);
  useEffect(() => {
    expose(nav);
  }, [expose, nav]);
  return null;
}

afterEach(() => {
  cleanup();
  navigate.mockClear();
});

describe("useAppNavigation", () => {
  it("leaves the view transition out of an ordinary navigation", () => {
    let nav: Navigation | null = null;
    render(<Probe expose={(value) => (nav = value)} />);

    act(() => nav!.go({ tab: "files" }));

    const options = navigate.mock.calls[0][1] as Record<string, unknown>;
    expect(options).not.toHaveProperty("viewTransition");
  });
});
