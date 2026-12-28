// Typed Redux hooks. Only the hooks in hooks/ use them; components never import them.
import type { RootState } from "@/redux/config/store";

import { useSelector } from "react-redux";

export const useAppSelector = useSelector.withTypes<RootState>();
