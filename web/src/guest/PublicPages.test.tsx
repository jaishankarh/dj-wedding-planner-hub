import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { HomeScreen } from "../HomeScreen";
import { clearBundles } from "./i18n";
import { PrivacyPage } from "./PrivacyPage";
import { PublicHome } from "./PublicHome";

const calls: string[] = [];

function serve({ me = 401, email = "family@example.test" as string | null } = {}) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      calls.push(url);
      if (url === "/api/public-contact") return new Response(JSON.stringify(email ? { email } : {}), { status: 200 });
      if (url === "/api/auth/me") return new Response(me === 200 ? JSON.stringify({ name: "Meera Seedwell", role: "super_admin" }) : "{}", { status: me });
      if (url.startsWith("/api/translations/")) return new Response(JSON.stringify({ "public.home.couple_bride": "ದೀಪಾ" }), { status: 200 });
      return new Response("{}", { status: 404 });
    }),
  );
}

beforeEach(() => {
  calls.length = 0;
  clearBundles();
  window.history.replaceState(null, "", "/?lang=en");
});

describe("the public home page", () => {
  it("names the couple and says what the site is, that there is no sign-up, what it emails and how to reach the families", async () => {
    serve();
    render(<PublicHome />);

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Deepa&Jaishankar");
    expect(screen.getByText(/private website for one family wedding/i)).toHaveTextContent(/invitations.*RSVPs.*travel.*stay/i);
    expect(screen.getByText(/there is no public sign-up/i)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Email we send" })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "family@example.test" })).toHaveAttribute("href", "mailto:family@example.test");
    expect(screen.getByRole("link", { name: "Staff sign-in" })).toHaveAttribute("href", "/sign-in");
    expect(screen.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy?lang=en");
  });

  it("asks the API for nothing but the contact address", async () => {
    serve();
    render(<PublicHome />);
    await screen.findByRole("link", { name: "family@example.test" });
    expect(calls).toEqual(["/api/public-contact"]);
  });

  it("still says how to reach the families when no address is set", async () => {
    serve({ email: null });
    render(<PublicHome />);
    expect(await screen.findByText(/ask the family member who invited you/i)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /@/ })).not.toBeInTheDocument();
  });

  it("is shown in the language picked", async () => {
    serve();
    window.history.replaceState(null, "", "/?lang=kn");
    render(<PublicHome />);
    expect(await screen.findByText("ದೀಪಾ")).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("kn");
  });
});

describe("`/`", () => {
  it("shows the public page to someone signed out", async () => {
    serve({ me: 401 });
    render(<HomeScreen />);
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Deepa");
  });

  it("shows a signed-in person their own home screen", async () => {
    serve({ me: 200 });
    render(<HomeScreen />);
    expect(await screen.findByTestId("me-name")).toBeInTheDocument();
    expect(screen.queryByText("Deepa")).not.toBeInTheDocument();
  });
});

describe("the privacy page", () => {
  it("says what is collected, why, who sees it, where it is kept, how long, and what a person can do", async () => {
    serve();
    render(<PrivacyPage />);

    for (const heading of [
      "Who is responsible",
      "What we collect",
      "Why we collect it",
      "Who sees it",
      "Where it is kept",
      "Services that handle it",
      "How long we keep it",
      "Seeing, correcting or deleting your details",
      "Stopping our emails",
    ]) {
      expect(screen.getByRole("heading", { name: heading })).toBeInTheDocument();
    }
    const page = within(screen.getByRole("main"));
    expect(page.getByText(/Jaishankar Hebballi/)).toBeInTheDocument();
    expect(page.getByText(/within 90 days of the last ceremony/i)).toBeInTheDocument();
    expect(page.getAllByText(/AI service/i).length).toBeGreaterThan(0);
    expect(page.getByText(/Aadhaar numbers/i)).toBeInTheDocument();
    for (const service of [/Amazon Web Services/, /Supabase/, /Google/, /WhatsApp/]) expect(page.getAllByText(service).length).toBeGreaterThan(0);
    expect(await screen.findAllByRole("link", { name: "family@example.test" })).not.toHaveLength(0);
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/?lang=en");
    expect(calls).toEqual(["/api/public-contact"]);
  });
});
