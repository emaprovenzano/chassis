// Whether the server answers. Only services dispatch these actions.
import type { PayloadAction } from "@reduxjs/toolkit";
import type { ServerState } from "@/globals/ts/types/ReduxInterfaces";

import { createSlice } from "@reduxjs/toolkit";

const initialState: ServerState = {
  down: false,
  online: false,
  unauthorized: false,
};

const ServerReducer = createSlice({
  name: "server",
  initialState,
  reducers: {
    serverChanged: (state, action: PayloadAction<Partial<ServerState>>) => {
      Object.assign(state, action.payload);
    },
  },
});

export const { serverChanged } = ServerReducer.actions;
export default ServerReducer.reducer;
