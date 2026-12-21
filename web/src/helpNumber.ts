// The Help Number (Spec 5.1, #273) as the web app shows it: the Setup screen and every Guest page's line.

export type HelpNumber = { name: string; phone: string };

/** An E.164 number as people write it: Indian numbers in the usual groups, others as stored. */
export function phoneText(phone: string): string {
  const india = /^\+91(\d{5})(\d{5})$/.exec(phone);
  return india ? `+91 ${india[1]} ${india[2]}` : phone;
}
