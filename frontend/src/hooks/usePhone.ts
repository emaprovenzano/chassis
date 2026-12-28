import { PHONE_QUERY } from "@/utils/PhoneUtils";
import { useMediaQuery } from "./useMediaQuery";

/** Whether to render the phone-only chrome (the top bar). Desktop hides it in the CSS too. */
export function usePhone(): boolean {
  return useMediaQuery(PHONE_QUERY);
}
