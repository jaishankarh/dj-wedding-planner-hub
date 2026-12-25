import { useEffect, useState } from "react";

// The Ceremony Asset files for the share sheet (Spec 4.4, #216), fetched from their public
// addresses before the tap: a share only opens during the tap itself. All or none: one that can't
// be fetched sends them all as links.

export type SendCard = { id: string; ceremony: string | null; content_type: string; address: string; file_name: string };
export type CardFiles = File[] | "loading" | "failed" | "off";

async function fetched(card: SendCard): Promise<File> {
  const response = await fetch(card.address);
  if (!response.ok) throw new Error("not served");
  return new File([await response.blob()], card.file_name, { type: card.content_type });
}

export function useCardFiles(cards: SendCard[], wanted: boolean): CardFiles {
  const key = wanted ? cards.map((c) => c.address).join("\n") : "";
  const [loaded, setLoaded] = useState<{ key: string; files: File[] | "failed" } | null>(null);
  useEffect(() => {
    if (!key) return;
    let live = true;
    Promise.all(cards.map(fetched)).then(
      (files) => live && setLoaded({ key, files }),
      () => live && setLoaded({ key, files: "failed" }),
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` stands for the cards
  }, [key]);
  if (!key) return "off";
  return loaded?.key === key ? loaded.files : "loading";
}
