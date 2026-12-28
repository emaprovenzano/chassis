// The "your turn" read marks. Only RunsTurnReadService dispatches this, and persists the map.
import type { PayloadAction } from "@reduxjs/toolkit";
import type { TurnReadState } from "@/globals/ts/types/ReduxInterfaces";

import { createSlice } from "@reduxjs/toolkit";

const initialState: TurnReadState = { read: {} };

const TurnReadReducer = createSlice({
  name: "turnRead",
  initialState,
  reducers: {
    turnReadReplaced: (
      state,
      action: PayloadAction<Record<string, string>>
    ) => {
      state.read = action.payload;
    },
  },
});

export const { turnReadReplaced } = TurnReadReducer.actions;
export default TurnReadReducer.reducer;
