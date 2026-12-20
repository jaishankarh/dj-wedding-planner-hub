import { Component, type ReactNode } from "react";
import { currentFailure, fail, onFailure } from "./clientErrors";

// Shown on staff and Guest screens alike when the app breaks (#149). English for now; Spec 4.2
// translates it for Guests. The reference is the first 8 characters of the request ID the error
// report names, so a Tech Deputy can find the report and the API calls beside it in the logs.

export function SomethingWentWrong({ reference, onReload }: { reference: string; onReload: () => void }) {
  return (
    <main className="mx-auto flex min-h-[70vh] max-w-md flex-col justify-center gap-4 px-4 py-10">
      <h1 className="text-2xl font-semibold text-stone-900">Something went wrong</h1>
      <p className="text-stone-700">This screen stopped working. Reload to try again.</p>
      <p className="text-stone-700">
        If it keeps happening, send this reference to the person who invited you. If you help run the
        wedding, send it to the Super Admin or a Tech Deputy.
      </p>
      <p className="rounded-lg bg-stone-100 px-4 py-3 text-center">
        <span className="block text-sm text-stone-600">Reference</span>
        <span data-testid="reference" className="font-mono text-2xl tracking-widest text-stone-900">
          {reference}
        </span>
      </p>
      <button
        type="button"
        onClick={onReload}
        className="rounded-lg bg-stone-900 px-4 py-3 text-base font-semibold text-white"
      >
        Reload
      </button>
    </main>
  );
}

type Props = { children: ReactNode; reload?: () => void };
type State = { reference: string | null };

/** The top-level error boundary: a render error, or one the global listeners caught, shows the reference screen. */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { reference: currentFailure() };
  private unsubscribe: () => void = () => undefined;

  static getDerivedStateFromError(): Partial<State> {
    // Stop rendering the broken children at once; componentDidCatch reports and sets the reference.
    return { reference: currentFailure() ?? "" };
  }

  componentDidMount() {
    this.unsubscribe = onFailure(() => this.setState({ reference: currentFailure() }));
  }

  componentWillUnmount() {
    this.unsubscribe();
  }

  componentDidCatch(error: Error) {
    fail("error", error);
    this.setState({ reference: currentFailure() });
  }

  render() {
    if (this.state.reference !== null)
      return <SomethingWentWrong reference={this.state.reference} onReload={this.props.reload ?? (() => window.location.reload())} />;
    return this.props.children;
  }
}
