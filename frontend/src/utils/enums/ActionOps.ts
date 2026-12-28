// The result of a service call. Callers compare against OpRes, never inspect errors: the service
// has already shown the toast. (An object, not an `enum`: the build forbids non-erasable syntax.)
export const OpRes = {
  success: "SUCCESS",
  fail: "FAIL",
} as const;

export type OpRes = (typeof OpRes)[keyof typeof OpRes];

/** The type of `OpRes.fail`, for a function that returns data or a failure. */
export type OpFail = typeof OpRes.fail;
