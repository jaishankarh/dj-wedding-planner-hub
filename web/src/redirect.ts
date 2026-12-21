/** Leaves the app for another address (Google's consent screen). A function of its own so tests can stand in for it. */
export function leaveFor(url: string): void {
  window.location.assign(url);
}
