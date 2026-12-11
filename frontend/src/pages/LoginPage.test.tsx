import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { LoginPage } from "./LoginPage";

function renderLogin() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <AuthProvider>
        <LoginPage />
      </AuthProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("LoginPage", () => {
  it("shows the API's message when the password is wrong", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ detail: "Wrong email or password." }), { status: 401 })),
    );
    renderLogin();
    await userEvent.type(screen.getByLabelText("Email"), "analyst@returnguard.dev");
    await userEvent.type(screen.getByLabelText("Password"), "nope");
    await userEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Wrong email or password.");
  });

  it("keeps the button disabled until both fields are filled", () => {
    renderLogin();
    expect(screen.getByRole("button", { name: "Log in" })).toBeDisabled();
  });

  it("fills a demo account in one click", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 200 })));
    renderLogin();
    await userEvent.click(screen.getByRole("button", { name: "Use analyst" }));
    expect(screen.getByLabelText("Email")).toHaveValue("analyst@returnguard.dev");
    expect(screen.getByLabelText("Password")).toHaveValue("analyst-demo-pass");
    expect(screen.getByRole("button", { name: "Log in" })).toBeEnabled();
  });

  it("says the server is starting when the health check is slow", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => {})));
    renderLogin();
    expect(await screen.findByRole("status", {}, { timeout: 4000 })).toHaveTextContent("Starting the server");
  });
});
