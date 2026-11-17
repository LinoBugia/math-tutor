import { Component, type ErrorInfo, type ReactNode } from "react";
import { useT } from "../lib/LanguageProvider";

type Props = { children: ReactNode };
type State = { error: Error | null };

/**
 * Ohne diese Grenze reisst ein einzelner Fehler die ganze Seite mit.
 *
 * `<Excalidraw>` laeuft im selben React-Root wie diese App. Faengt niemand einen
 * Render- oder Effektfehler ab, haengt React den kompletten Baum aus — sichtbar
 * als weisse Seite, die sich nur per Reload beheben laesst. Genau dieses Symptom
 * war gemeldet. Hier bleibt der Fehler stattdessen lesbar und die Seite bedienbar.
 *
 * Wichtig: Fehler aus Event-Handlern faengt React grundsaetzlich NICHT ab —
 * die landen weiterhin in der Konsole.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("Caught by the ErrorBoundary:", error, info.componentStack);
  }

  render(): ReactNode {
    const { error } = this.state;
    if (!error) return this.props.children;
    return <CrashScreen message={error.message} />;
  }
}

/**
 * Eigene Funktionskomponente, weil Klassenkomponenten keine Hooks nutzen koennen —
 * die Sprachwahl kommt aber ueber einen Context.
 */
function CrashScreen({ message }: { message: string }) {
  const t = useT();

  return (
    <div className="crash">
      <div className="crash__box">
        <h1 className="crash__title">{t("crash.title")}</h1>
        <p className="crash__text">{t("crash.text")}</p>
        <pre className="out">{message}</pre>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => window.location.reload()}
        >
          {t("crash.reload")}
        </button>
      </div>
    </div>
  );
}
