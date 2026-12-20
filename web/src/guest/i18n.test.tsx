import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ENGLISH } from "./catalogue";
import { GuestFrame } from "./GuestFrame";
import { clearBundles, fill, formatDate, formatNumber, formatTime, type Language } from "./i18n";
import { useT } from "./useT";

function serveBundles(bundles: Partial<Record<Language, Record<string, string> | number>>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const language = String(input).split("/").pop() as Language;
    const bundle = bundles[language];
    if (bundle === undefined) return new Response("{}", { status: 404 });
    if (typeof bundle === "number") return new Response("oops", { status: bundle });
    return new Response(JSON.stringify(bundle), { status: 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function Probe({ values = { guest_name: "Meera Fakename" } }: { values?: Record<string, string | number> }) {
  const t = useT();
  return (
    <>
      <p data-testid="attending">{t("rsvp.attending")}</p>
      <p data-testid="save">{t("rsvp.save")}</p>
      <p data-testid="greeting">{t("guest.preview.greeting", values)}</p>
    </>
  );
}

describe("useT on a Guest page", () => {
  beforeEach(() => clearBundles());

  it("shows English straight away, from the bundled catalogue, without asking the API", () => {
    const fetchMock = serveBundles({});
    render(
      <GuestFrame language="en">
        <Probe />
      </GuestFrame>,
    );

    expect(screen.getByTestId("attending")).toHaveTextContent("Attending");
    expect(screen.getByTestId("greeting")).toHaveTextContent("Namaste, Meera Fakename!");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows the language's text once its bundle arrives, and English for any string it lacks", async () => {
    serveBundles({ kn: { "rsvp.attending": "ಬರುತ್ತೇನೆ", "guest.preview.greeting": "ನಮಸ್ಕಾರ, {guest_name}!" } });
    render(
      <GuestFrame language="kn">
        <Probe />
      </GuestFrame>,
    );

    expect(await screen.findByText("ಬರುತ್ತೇನೆ")).toBeInTheDocument();
    expect(screen.getByTestId("greeting")).toHaveTextContent("ನಮಸ್ಕಾರ, Meera Fakename!");
    expect(screen.getByTestId("save")).toHaveTextContent("Save answers");
  });

  it("stays in English when the bundle can't be fetched", async () => {
    const fetchMock = serveBundles({ ta: 500 });
    render(
      <GuestFrame language="ta">
        <Probe />
      </GuestFrame>,
    );

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/api/translations/ta"));
    expect(screen.getByTestId("attending")).toHaveTextContent("Attending");
  });

  it("uses English for a translation whose placeholders differ from the English", async () => {
    serveBundles({ hi: { "guest.preview.greeting": "नमस्ते!", "rsvp.attending": "आ रहे हैं" } });
    render(
      <GuestFrame language="hi">
        <Probe />
      </GuestFrame>,
    );

    expect(await screen.findByText("आ रहे हैं")).toBeInTheDocument();
    expect(screen.getByTestId("greeting")).toHaveTextContent("Namaste, Meera Fakename!");
  });

  it("never throws for a missing value", () => {
    serveBundles({});
    render(
      <GuestFrame language="en">
        <Probe values={{}} />
      </GuestFrame>,
    );

    expect(screen.getByTestId("greeting")).toHaveTextContent("Namaste, !");
  });

  it("fetches each language once per page load", async () => {
    const fetchMock = serveBundles({ kn: { "rsvp.attending": "ಬರುತ್ತೇನೆ" } });
    const { unmount } = render(
      <GuestFrame language="kn">
        <Probe />
      </GuestFrame>,
    );
    await screen.findByText("ಬರುತ್ತೇನೆ");
    unmount();
    render(
      <GuestFrame language="kn">
        <Probe />
      </GuestFrame>,
    );

    expect(await screen.findByText("ಬರುತ್ತೇನೆ")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("sets <html lang> to the page's language and puts it back when the page goes", () => {
    serveBundles({});
    const { unmount } = render(
      <GuestFrame language="ta">
        <Probe />
      </GuestFrame>,
    );

    expect(document.documentElement.lang).toBe("ta");
    unmount();
    expect(document.documentElement.lang).toBe("en");
  });
});

describe("fill", () => {
  it("fills each placeholder once and never fills a value into a value", () => {
    expect(fill("You are invited to {ceremony} on {date}.", { ceremony: "{date}", date: "14 Feb" })).toBe(
      "You are invited to {date} on 14 Feb.",
    );
  });
});

describe("dates, times and numbers in the page's language", () => {
  const day = new Date(Date.UTC(2027, 1, 14, 12, 30));

  it("writes the month name the way each language writes it", () => {
    expect(formatDate(day, "en")).toContain("Feb");
    expect(formatDate(day, "kn")).toContain("ಫೆಬ್ರ");
    expect(formatDate(day, "hi")).toContain("फ़र");
    expect(formatDate(day, "ta")).toContain("பிப்");
  });

  it("writes times and numbers with the Indian locale of the language", () => {
    expect(formatTime(day, "en")).toMatch(/6:00\s?pm/i); // India time
    expect(formatNumber(1234567, "en")).toBe("12,34,567");
  });
});

describe("the catalogue", () => {
  it("is bundled into the build in English", () => {
    expect(ENGLISH["rsvp.attending"]).toBe("Attending");
  });
});
