import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => {
  cleanup(); // remove what each test rendered, so tests do not see each other's screens
  sessionStorage.clear();
});
