import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CeremonyMedia } from "./CeremonyMedia";

const CARD = { id: "a1", kind: "card", label: "Wedding card", url: "/ceremony-assets/x/card.png", content_type: "image/png" } as const;
const CLIP = { id: "a2", kind: "video", label: "Our clip", url: "/ceremony-assets/x/clip.mp4", content_type: "video/mp4" } as const;
const PDF = { id: "a3", kind: "card", label: "Printed card", url: "/ceremony-assets/x/card.pdf", content_type: "application/pdf" } as const;
const LINKS = { photo_album: "https://album.seed.invalid/a", live_stream: "https://live.seed.invalid/s" };

const opensInNewTab = (link: HTMLElement, href: string) => {
  expect(link).toHaveAttribute("href", href);
  expect(link).toHaveAttribute("target", "_blank");
  expect(link).toHaveAttribute("rel", "noopener noreferrer");
};

describe("a Ceremony's assets and links on a link page", () => {
  it("shows an image lazily with the label as its alternative text", () => {
    render(<CeremonyMedia assets={[CARD]} links={{}} />);

    const image = screen.getByRole("img", { name: "Wedding card" });
    expect(image).toHaveAttribute("src", CARD.url);
    expect(image).toHaveAttribute("loading", "lazy");
    expect(image).toHaveAttribute("decoding", "async");
  });

  it("plays a video inline, never by itself and not fetched until asked", () => {
    render(<CeremonyMedia assets={[CLIP]} links={{}} />);

    const video = screen.getByLabelText("Our clip") as HTMLVideoElement;
    expect(video.tagName).toBe("VIDEO");
    expect(video).toHaveAttribute("src", CLIP.url);
    expect(video).toHaveAttribute("controls");
    expect(video).toHaveAttribute("playsinline");
    expect(video).toHaveAttribute("preload", "none");
    expect(video).not.toHaveAttribute("autoplay");
  });

  it("links a PDF and the external links to open in a new tab", () => {
    render(<CeremonyMedia assets={[PDF]} links={LINKS} />);

    opensInNewTab(screen.getByRole("link", { name: "Open Printed card (PDF)" }), PDF.url);
    opensInNewTab(screen.getByRole("link", { name: "Photo album" }), LINKS.photo_album);
    opensInNewTab(screen.getByRole("link", { name: "Watch live" }), LINKS.live_stream);
  });

  it("leaves a link to a picture or video that fails to load", () => {
    render(<CeremonyMedia assets={[CARD, CLIP]} links={{}} />);

    fireEvent.error(screen.getByRole("img", { name: "Wedding card" }));
    fireEvent.error(screen.getByLabelText("Our clip"));

    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    opensInNewTab(screen.getByRole("link", { name: "Open Wedding card" }), CARD.url);
    opensInNewTab(screen.getByRole("link", { name: "Open Our clip" }), CLIP.url);
  });

  it("shows nothing for a Ceremony with neither", () => {
    const { container } = render(<CeremonyMedia assets={[]} links={{}} />);

    expect(container).toBeEmptyDOMElement();
  });
});
