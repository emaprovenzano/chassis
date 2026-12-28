// The run list of this project. Only services dispatch these actions.
import type { PayloadAction } from "@reduxjs/toolkit";
import type { RunsState } from "@/globals/ts/types/ReduxInterfaces";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";

import { createSlice } from "@reduxjs/toolkit";

const initialState: RunsState = {
  items: [],
  loaded: false,
  fetchedAt: Date.now(),
  error: null,
};

const RunsReducer = createSlice({
  name: "runs",
  initialState,
  reducers: {
    runsReceived: (
      state,
      action: PayloadAction<{ runs: RunSummary[]; at: number }>
    ) => {
      state.items = action.payload.runs;
      state.fetchedAt = action.payload.at;
      state.error = null;
      state.loaded = true;
    },
    /** A run put in by hand (a session just created) before the server's list has it. */
    runUpserted: (
      state,
      action: PayloadAction<{ run: RunSummary; at: number }>
    ) => {
      const { run, at } = action.payload;
      const index = state.items.findIndex((item) => item.run_id === run.run_id);
      if (index < 0) {
        state.items.unshift(run);
      } else {
        state.items[index] = run;
      }
      state.fetchedAt = at;
    },
    /** A newer summary of a run already in the list; one the list does not have stays out. */
    runUpdated: (
      state,
      action: PayloadAction<{ run: RunSummary; at: number }>
    ) => {
      const { run, at } = action.payload;
      const index = state.items.findIndex((item) => item.run_id === run.run_id);
      if (index >= 0) {
        state.items[index] = run;
        state.fetchedAt = at;
      }
    },
    /** Deleted runs leave at once, without waiting for the next fetch. */
    runsRemoved: (state, action: PayloadAction<string[]>) => {
      state.items = state.items.filter(
        (item) => !action.payload.includes(item.run_id)
      );
    },
    runsFailed: (state, action: PayloadAction<string>) => {
      // Still not loaded: a failed first fetch is not an empty project.
      state.error = action.payload;
    },
  },
});

export const {
  runsReceived,
  runUpserted,
  runUpdated,
  runsRemoved,
  runsFailed,
} = RunsReducer.actions;
export default RunsReducer.reducer;
