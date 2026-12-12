import { pageTitle } from "./route";

describe("browser tab titles", () => {
  test("each screen names itself; signed out it is the sign-in page", () => {
    expect(pageTitle({ page: "case", id: "PR-26-9302" }, true)).toBe("PR-26-9302 · QUOMP");
    expect(pageTitle({ page: "cases", stage: "all" }, true)).toBe("All cases · QUOMP");
    expect(pageTitle({ page: "suppliers" }, true)).toBe("Suppliers · QUOMP");
    expect(pageTitle({ page: "case", id: "PR-26-9302" }, false)).toBe("Sign in · QUOMP");
  });
});
