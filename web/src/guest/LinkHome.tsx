import { useId, type ReactNode } from "react";
import { Attendance, CeremonyAttendance, EveryoneComing } from "./Attendance";
import { CeremonyMedia } from "./CeremonyMedia";
import { StayQuestions } from "./Stay";
import { AGE_GROUP_KEYS, KIND_KEYS, type LinkCeremony, type LinkGuest, type LinkHomeData } from "./linkTypes";
import { PrivacyChoices } from "./PrivacyChoices";
import { useT } from "./useT";

// The Household home and the Guest home (Spec 4.3, #195): who is in the Household and the Ceremonies
// each is invited to. A Guest Link opens on its own Guest, with the rest of the Household after.

export function LinkHome({ home, onStale }: { home: LinkHomeData; onStale: () => void }) {
  const t = useT();
  const own = home.guests.find((g) => g.id === home.opens_on);
  const others = home.guests.filter((g) => g !== own);
  const mine = home.ceremonies.filter((c) => own?.ceremonies.includes(c.id));
  const rest = home.ceremonies.filter((c) => !mine.includes(c));
  const cards = (ceremonies: LinkCeremony[]) => ceremonies.map((c) => <CeremonyCard key={c.id} ceremony={c} guests={home.guests} />);
  const page = (
    <>
      <header className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold">{own ? own.name : home.household.name}</h1>
        {own && <p className="text-base text-stone-600">{home.household.name}</p>}
      </header>
      <EveryoneComing />
      {own ? (
        <>
          <Section title={t("link.your_ceremonies")}>{mine.length > 0 ? cards(mine) : <p className="text-base text-stone-600">{t("link.no_ceremonies")}</p>}</Section>
          {others.length > 0 && (
            <Section title={t("link.others")}>
              <GuestList guests={others} ceremonies={home.ceremonies} />
              {cards(rest)}
            </Section>
          )}
        </>
      ) : (
        <>
          <Section title={t("link.household")}>
            <GuestList guests={home.guests} ceremonies={home.ceremonies} />
          </Section>
          {home.ceremonies.length > 0 && <Section title={t("link.ceremonies")}>{cards(home.ceremonies)}</Section>}
        </>
      )}
      <StayQuestions guests={home.guests} ceremonies={home.ceremonies} />
    </>
  );
  // Health Notes and Your consents come after the Save answers bar, so it never covers their forms.
  return (
    <>
      <Attendance home={home} onStale={onStale}>{page}</Attendance>
      <PrivacyChoices home={home} onStale={onStale} />
    </>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="text-lg font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function GuestList({ guests, ceremonies }: { guests: LinkGuest[]; ceremonies: LinkCeremony[] }) {
  const t = useT();
  return (
    <ul className="divide-y divide-stone-200 rounded-2xl border border-stone-200 bg-white px-4">
      {guests.map((guest) => {
        const invited = ceremonies.filter((c) => guest.ceremonies.includes(c.id));
        return (
          <li key={guest.id} className="flex flex-col gap-1 py-3">
            <p className="flex items-baseline justify-between gap-3">
              <span className="text-base font-medium">{guest.name}</span>
              <span className="shrink-0 text-sm text-stone-600">{t(AGE_GROUP_KEYS[guest.age_group])}</span>
            </p>
            <p className="flex flex-wrap gap-x-3 gap-y-1 text-sm text-stone-600">
              {invited.length > 0 ? invited.map((c) => <span key={c.id}>{c.name}</span>) : t("link.no_ceremonies")}
            </p>
          </li>
        );
      })}
    </ul>
  );
}

function CeremonyCard({ ceremony, guests }: { ceremony: LinkCeremony; guests: LinkGuest[] }) {
  const t = useT();
  const invited = guests.filter((g) => g.ceremonies.includes(ceremony.id));
  return (
    <article className="flex flex-col gap-2 rounded-2xl border border-stone-200 bg-white px-4 py-4">
      <div>
        <p className="text-sm text-rose-700">{t(KIND_KEYS[ceremony.kind])}</p>
        <h3 className="text-xl font-semibold">{ceremony.name}</h3>
      </div>
      <p className="text-base">
        {ceremony.date}
        {ceremony.start_time && ` · ${ceremony.start_time}`}
      </p>
      <p className="text-base text-stone-700">{`${ceremony.venue}, ${ceremony.city}`}</p>
      <CeremonyAttendance
        ceremony={ceremony}
        guests={invited}
        fallback={<p className="text-sm text-stone-600">{t("link.invited", { names: invited.map((g) => g.name).join(", ") })}</p>}
      />
      <CeremonyMedia assets={ceremony.assets} links={ceremony.external_links} />
    </article>
  );
}
