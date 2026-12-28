import type { TurnRead } from "@/services/RunsTurnReadService";
import { useAppSelector } from "@/redux/config/CustomHooks";

export function useTurnRead(): TurnRead {
  return useAppSelector((state) => state.turnRead.read);
}
