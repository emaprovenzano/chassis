// @vitest-environment jsdom
import { act, fireEvent, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useThreadScroll } from "./useThreadScroll";

class FakeResizeObserver {
  static instances: FakeResizeObserver[] = [];
  callback: ResizeObserverCallback;
  disconnected = false;
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback;
    FakeResizeObserver.instances.push(this);
  }
  observe() {
    return undefined;
  }
  unobserve() {
    return undefined;
  }
  disconnect() {
    this.disconnected = true;
  }
  trigger() {
    this.callback([], this as unknown as ResizeObserver);
  }
}

function Harness({ runId }: { runId: string }) {
  const { scrollRef, handleScroll } = useThreadScroll({
    runId,
    timeline: null,
    historyTimelines: null,
    liveText: "",
    approvals: null,
    status: "idle",
    activityLabel: undefined,
    lastResultSeq: -1,
    loaded: false,
    loadMore: () => undefined,
  });
  return <div data-testid="scroll" ref={scrollRef} onScroll={handleScroll} />;
}

beforeEach(() => {
  FakeResizeObserver.instances = [];
  vi.stubGlobal("ResizeObserver", FakeResizeObserver);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function setup() {
  const { getByTestId, unmount } = render(<Harness runId="S-1" />);
  const element = getByTestId("scroll");
  let height = 400;
  let top = 0;
  Object.defineProperty(element, "clientHeight", {
    configurable: true,
    get: () => height,
  });
  Object.defineProperty(element, "scrollHeight", {
    configurable: true,
    get: () => 500,
  });
  Object.defineProperty(element, "scrollTop", {
    configurable: true,
    get: () => top,
    set: (value: number) => {
      top = value;
    },
  });
  const observer = FakeResizeObserver.instances.at(-1)!;
  // First notification records the starting height.
  act(() => observer.trigger());
  return {
    element,
    observer,
    unmount,
    setHeight: (value: number) => {
      height = value;
    },
    getTop: () => top,
    setTop: (value: number) => {
      top = value;
    },
  };
}

describe("useThreadScroll", () => {
  it("re-pins to the bottom when the scroll box height changes while at the bottom", () => {
    const { observer, setHeight, getTop, setTop } = setup();
    setTop(100);

    setHeight(350);
    act(() => observer.trigger());

    expect(getTop()).toBe(500);
  });

  it("does nothing on a height change when the user scrolled up", () => {
    const { element, observer, setHeight, getTop, setTop } = setup();
    setTop(0);
    fireEvent.scroll(element);

    setHeight(350);
    act(() => observer.trigger());

    expect(getTop()).toBe(0);
  });

  it("disconnects when the run changes", () => {
    const { observer, unmount } = setup();
    unmount();
    expect(observer.disconnected).toBe(true);
  });
});
