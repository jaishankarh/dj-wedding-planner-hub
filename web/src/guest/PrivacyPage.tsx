import type { CatalogueKey } from "./catalogue";
import { Card, Contact, Footer, Ornament, PageLink, PublicFrame, Section } from "./PublicFrame";
import { useContact } from "./useContact";
import { useT } from "./useT";

// The public privacy page (#378). Its words are legal Catalogue strings and must agree with the
// Privacy Notice (#207) and ADR-024.

type Block = { title: CatalogueKey; text?: CatalogueKey[]; list?: CatalogueKey[]; after?: CatalogueKey[] };

const SECTIONS: Block[] = [
  { title: "privacy.who.title", text: ["privacy.who.body"] },
  {
    title: "privacy.collect.title",
    list: ["privacy.collect.people", "privacy.collect.answers", "privacy.collect.travel", "privacy.collect.health", "privacy.collect.id", "privacy.collect.technical"],
    after: ["privacy.collect.children"],
  },
  { title: "privacy.why.title", text: ["privacy.why.body"] },
  { title: "privacy.see.title", text: ["privacy.see.body", "privacy.see.vendors", "privacy.see.link"] },
  { title: "privacy.where.title", text: ["privacy.where.body"] },
  { title: "privacy.services.title", list: ["privacy.services.aws", "privacy.services.database", "privacy.services.ai", "privacy.services.google", "privacy.services.messaging"] },
  { title: "privacy.keep.title", text: ["privacy.keep.body", "privacy.keep.record"] },
  { title: "privacy.rights.title", text: ["privacy.rights.body"] },
  { title: "privacy.stop.title", text: ["privacy.stop.body"] },
];

export function PrivacyPage() {
  return (
    <PublicFrame>
      <Content />
    </PublicFrame>
  );
}

function Content() {
  const t = useT();
  const email = useContact();
  return (
    <>
      <Card>
        <header className="flex flex-col gap-3 text-center">
          <h1 className="font-formal text-4xl font-medium text-rose-900">{t("privacy.title")}</h1>
          <Ornament />
          <p className="font-formal text-xl text-stone-700">{t("privacy.intro")}</p>
        </header>
        {SECTIONS.map(({ title, text, list, after }) => (
          <Section key={title} title={t(title)}>
            {text?.map((key) => <p key={key}>{t(key)}</p>)}
            {list && (
              <ul className="list-disc space-y-2 pl-5 marker:text-amber-700">
                {list.map((key) => <li key={key}>{t(key)}</li>)}
              </ul>
            )}
            {after?.map((key) => <p key={key}>{t(key)}</p>)}
          </Section>
        ))}
        <Contact email={email} />
      </Card>
      <Footer>
        <PageLink to="/">{t("public.nav.home")}</PageLink>
      </Footer>
    </>
  );
}
