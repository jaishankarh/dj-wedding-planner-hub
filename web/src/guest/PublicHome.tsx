import { navigate } from "../router";
import { Card, Contact, Footer, Ornament, PageLink, PublicFrame, Section } from "./PublicFrame";
import { useContact } from "./useContact";
import { useT } from "./useT";

// The home page for someone signed out (#378): what the site is, that there is no sign-up, what
// email it sends and how to reach the families.

export function PublicHome() {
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
        <header className="flex flex-col items-center gap-4 text-center">
          <p className="text-sm tracking-[0.2em] text-amber-800 uppercase">{t("public.home.eyebrow")}</p>
          <h1 className="font-formal flex flex-col items-center text-5xl leading-tight font-medium text-rose-900">
            <span>{t("public.home.couple_bride")}</span>
            <span className="text-3xl text-amber-700">&amp;</span>
            <span>{t("public.home.couple_groom")}</span>
          </h1>
          <Ornament />
          <p className="font-formal text-xl leading-relaxed text-stone-700">{t("public.home.intro")}</p>
        </header>
        <Section title={t("public.home.invited_title")}>
          <p>{t("public.home.invited_body")}</p>
        </Section>
        <Section title={t("public.home.signup_title")}>
          <p>{t("public.home.signup_body")}</p>
        </Section>
        <Section title={t("public.home.email_title")}>
          <p>{t("public.home.email_body")}</p>
        </Section>
        <Contact email={email} />
      </Card>
      <Footer>
        <PageLink to="/privacy">{t("public.nav.privacy")}</PageLink>
        <a
          href="/sign-in"
          onClick={(e) => { e.preventDefault(); navigate("/sign-in"); }}
          className="inline-flex min-h-11 items-center px-2 underline underline-offset-4"
        >
          {t("public.nav.staff")}
        </a>
      </Footer>
    </>
  );
}
