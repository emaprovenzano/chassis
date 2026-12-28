import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { markSeen } from "@/services/RunsUnreadService";

const BOTTOM_THRESHOLD_PX = 32;

interface ThreadScrollInputs {
  runId: string;
  /** What changes the thread's height: the scroll follows the bottom after each of these. */
  timeline: unknown;
  historyTimelines: unknown;
  liveText: string;
  approvals: unknown;
  status: string;
  activityLabel: string | undefined;
  /** Highest turn-end seq seen in the log: reaching the bottom marks it seen. */
  lastResultSeq: number;
  /** Whether the first snapshot or history has arrived. */
  loaded: boolean;
  loadMore: () => void;
}

/** Scrolling of the chat thread: stick to the bottom, keep place when older messages are added. */
export function useThreadScroll({
  runId,
  timeline,
  historyTimelines,
  liveText,
  approvals,
  status,
  activityLabel,
  lastResultSeq,
  loaded,
  loadMore,
}: ThreadScrollInputs) {
  const historyAnchor = useRef<{ height: number; top: number } | null>(null);
  const [atBottom, setAtBottom] = useState(true);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);

  useLayoutEffect(() => {
    const element = scrollRef.current;
    if (!element) {
      return;
    }
    const anchor = historyAnchor.current;
    if (anchor) {
      // Older messages were prepended: keep what the user was reading in place.
      historyAnchor.current = null;
      element.scrollTop = anchor.top + (element.scrollHeight - anchor.height);
      return;
    }
    if (stickToBottom.current) {
      element.scrollTop = element.scrollHeight;
    }
  }, [timeline, historyTimelines, liveText, approvals, status, activityLabel]);

  useEffect(() => {
    if (!loaded) {
      return;
    }
    const element = scrollRef.current;
    if (!element) {
      return;
    }
    stickToBottom.current = true;
    if (typeof element.scrollTo === "function") {
      element.scrollTo({ top: element.scrollHeight, behavior: "auto" });
    } else {
      element.scrollTop = element.scrollHeight;
    }
  }, [loaded]);

  useEffect(() => {
    const element = scrollRef.current;
    if (!element || typeof ResizeObserver === "undefined") {
      return;
    }
    let lastHeight = element.clientHeight;
    const observer = new ResizeObserver(() => {
      const height = element.clientHeight;
      if (height === lastHeight) {
        return;
      }
      lastHeight = height;
      if (stickToBottom.current) {
        element.scrollTop = element.scrollHeight;
      }
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [runId]);

  useEffect(() => {
    if (atBottom && lastResultSeq >= 0) {
      markSeen(runId, lastResultSeq);
    }
  }, [atBottom, lastResultSeq, runId]);

  function loadEarlier() {
    const element = scrollRef.current;
    if (element) {
      historyAnchor.current = {
        height: element.scrollHeight,
        top: element.scrollTop,
      };
    }
    loadMore();
  }

  function handleScroll() {
    const element = scrollRef.current;
    if (!element) {
      return;
    }
    const distance =
      element.scrollHeight - element.scrollTop - element.clientHeight;
    const stick = distance <= BOTTOM_THRESHOLD_PX;
    stickToBottom.current = stick;
    setAtBottom(stick);
  }

  const jumpToLatest = useCallback(() => {
    const element = scrollRef.current;
    if (!element) {
      return;
    }
    stickToBottom.current = true;
    setAtBottom(true);
    element.scrollTop = element.scrollHeight;
  }, []);

  return { scrollRef, atBottom, handleScroll, jumpToLatest, loadEarlier };
}
