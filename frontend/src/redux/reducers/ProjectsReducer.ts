// The registered projects and the live counts of the event stream. Only services dispatch these.
import type { PayloadAction } from "@reduxjs/toolkit";
import type { ProjectsSliceState } from "@/globals/ts/types/ReduxInterfaces";
import type { ProjectCard } from "@/globals/ts/types/ResInterfaces";
import type { LivePayload } from "@/services/LiveFeedService";

import { createSlice } from "@reduxjs/toolkit";

const initialState: ProjectsSliceState = {
  items: [],
  loaded: false,
  live: {},
  userProposals: 0,
};

const ProjectsReducer = createSlice({
  name: "projects",
  initialState,
  reducers: {
    projectsReceived: (state, action: PayloadAction<ProjectCard[]>) => {
      state.items = action.payload;
      state.loaded = true;
    },
    liveReceived: (state, action: PayloadAction<LivePayload>) => {
      state.live = action.payload.projects ?? {};
      state.userProposals = action.payload.user_proposals ?? 0;
    },
  },
});

export const { projectsReceived, liveReceived } = ProjectsReducer.actions;
export default ProjectsReducer.reducer;
