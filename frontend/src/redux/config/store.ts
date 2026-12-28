// The Redux store of this document. The shell and each project frame are separate documents, so
// each has its own store; nothing is shared between them through it. Slices come from
// redux/reducers/; persisted state is not used, so there is no redux-persist.
import {
  combineReducers,
  configureStore,
  createAction,
} from "@reduxjs/toolkit";

import ProjectsReducer from "@/redux/reducers/ProjectsReducer";
import RunsReducer from "@/redux/reducers/RunsReducer";
import ServerReducer from "@/redux/reducers/ServerReducer";
import TurnReadReducer from "@/redux/reducers/TurnReadReducer";

const appReducer = combineReducers({
  runs: RunsReducer,
  projects: ProjectsReducer,
  server: ServerReducer,
  turnRead: TurnReadReducer,
});

/** Back to the initial state of every slice (tests start each case from it). */
export const resetState = createAction("app/reset");

export const store = configureStore({
  reducer: (state, action) =>
    appReducer(resetState.match(action) ? undefined : state, action),
  devTools: import.meta.env.MODE !== "production",
});

export type RootState = ReturnType<typeof appReducer>;
export type AppDispatch = typeof store.dispatch;
