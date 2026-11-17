import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode, RefObject } from "react";
import { Group, Panel, Separator, useDefaultLayout } from "react-resizable-panels";
import type { TutorChatMode, TutorChatPort } from "./contract";
import { TutorChatHeader } from "./TutorChatHeader";
import { TutorChatThread } from "./TutorChatThread";
import { useT } from "../../lib/LanguageProvider";
import styles from "./TutorChatSurface.module.css";

/**
 * Responsive Huelle um das Tutor-Panel.
 *
 * Panel-Modi statt frei draggbarer Fenster (bewusste UX-Entscheidung des
 * Auftrags):
 *
 *   Desktop  ≥1024 px  rechts gedockt, horizontal resizebar (400 px, 320–560 px)
 *   Tablet   768–1023   unten gedockt, vertikal resizebar
 *   Mobil    <768 px    Fullscreen-Sheet über der Arbeitsfläche
 *   überall             ein-/ausklappbar
 *
 * Die Breakpoints messen die **eigene Containerbreite**, nicht das Fenster.
 * Damit ist die Surface auch in einer schmalen Spalte korrekt und in der Demo
 * ohne Browser-Resize vorführbar.
 *
 * `mode: "floating"` ist im Vertrag vorgesehen, aber hier noch nicht
 * implementiert: Es rendert den sicheren Docked-Fallback.
 */

type SurfaceLayout = "desktop" | "tablet" | "mobile";

const TABLET_MIN_WIDTH = 768;
const DESKTOP_MIN_WIDTH = 1024;

function layoutForWidth(width: number): SurfaceLayout {
  if (width >= DESKTOP_MIN_WIDTH) return "desktop";
  if (width >= TABLET_MIN_WIDTH) return "tablet";
  return "mobile";
}

function useSurfaceLayout(ref: RefObject<HTMLDivElement | null>): SurfaceLayout {
  const [layout, setLayout] = useState<SurfaceLayout>("desktop");

  useEffect(() => {
    const element = ref.current;
    if (!element) return;

    const observer = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect.width ?? element.clientWidth;
      setLayout(layoutForWidth(width));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);

  return layout;
}

const MODE_VALUES: readonly TutorChatMode[] = ["docked", "minimized", "fullscreen", "floating"];

/**
 * Persistiert wird ausschliesslich die UI-Praeferenz (Modus und Panelgroesse),
 * niemals Chatinhalt, Verlauf oder Tokens.
 */
function readStoredMode(key: string, fallback: TutorChatMode): TutorChatMode {
  try {
    const stored = window.localStorage.getItem(`${key}:mode`);
    return MODE_VALUES.find((mode) => mode === stored) ?? fallback;
  } catch {
    return fallback;
  }
}

function writeStoredMode(key: string, mode: TutorChatMode): void {
  try {
    window.localStorage.setItem(`${key}:mode`, mode);
  } catch {
    // Privatmodus oder blockierter Storage darf die Surface nicht beeintraechtigen.
  }
}

export type TutorChatSurfaceProps = {
  port: TutorChatPort;
  /** Inhalt neben/über dem Chat — im Produkt spaeter die Arbeitsfläche. */
  children?: ReactNode;
  initialMode?: TutorChatMode;
  /** Namensraum fuer die lokal gespeicherte UI-Praeferenz. */
  persistenceKey?: string;
  className?: string;
  /**
   * Is the chat on the page at all? (order 55 §5)
   *
   * `false` means **nothing** of the chat is in the DOM: no panel, no separator,
   * no collapsed rail, no mobile sheet — not an empty frame either. The work
   * panel with `children` stays exactly where it is, so the canvas is never
   * remounted when the chat appears. Default `true`: the demos have no flow and
   * always show their chat.
   */
  chatOpen?: boolean;
};

export function TutorChatSurface({
  port,
  children,
  initialMode = "docked",
  persistenceKey = "tutor-chat",
  className,
  chatOpen = true,
}: TutorChatSurfaceProps) {
  const t = useT();
  const rootRef = useRef<HTMLDivElement>(null);
  const layout = useSurfaceLayout(rootRef);

  const [mode, setMode] = useState<TutorChatMode>(() => readStoredMode(persistenceKey, initialMode));
  useEffect(() => writeStoredMode(persistenceKey, mode), [mode, persistenceKey]);

  /*
   * When the chat appears (order 55: "erst dann geht rechts der Chat auf"), it
   * opens — even if it was collapsed the last time it was on the page. A chat
   * that arrives as a collapsed rail would not have "opened".
   */
  const wasOpen = useRef(chatOpen);
  useEffect(() => {
    if (chatOpen && !wasOpen.current) setMode((current) => (current === "minimized" ? "docked" : current));
    wasOpen.current = chatOpen;
  }, [chatOpen]);

  // Beide Layouts werden getrennt gespeichert, damit ein Wechsel zwischen
  // Desktop- und Tablet-Anordnung die jeweils andere Groesse nicht ueberschreibt.
  const horizontalLayout = useDefaultLayout({
    id: `${persistenceKey}:horizontal`,
    onlySaveAfterUserInteractions: true,
  });
  const verticalLayout = useDefaultLayout({
    id: `${persistenceKey}:vertical`,
    onlySaveAfterUserInteractions: true,
  });

  const minimize = useCallback(() => setMode("minimized"), []);
  const expand = useCallback(
    () => setMode(layout === "mobile" ? "fullscreen" : "docked"),
    [layout],
  );

  const isMinimized = mode === "minimized";
  const isDesktop = layout === "desktop";
  const effectiveMode: TutorChatMode = isMinimized
    ? "minimized"
    : layout === "mobile"
      ? "fullscreen"
      : "docked";
  const isAnswering = port.messages.some((message) => message.state === "streaming");

  const panel = (
    <section className={styles.panel} aria-label={t("chat.surface.ariaLabel")} data-flow="chat">
      <TutorChatHeader port={port} layout={layout} onMinimize={minimize} />
      <TutorChatThread port={port} />
    </section>
  );

  const openButtonLabel = isAnswering ? t("chat.open.speaking") : t("chat.open");

  /**
   * **Eine** Struktur fuer alle drei Modi — und das ist kein Stilfrage.
   *
   * Bis Auftrag 12 rendere diese Datei `children` in drei verschiedenen
   * Zweigen (gedockt in einer `Group`, eingeklappt und mobil in einem eigenen
   * `div`) und setzte zusaetzlich `key={layout}` an der `Group`. Solange die
   * Arbeitsflaeche eine Platzhalterkarte war, fiel das nicht auf.
   *
   * Mit dem echten Canvas darin ist jeder dieser Wechsel ein Unmount: React
   * baut den Teilbaum an der neuen Stelle neu auf, Excalidraw startet mit leerer
   * Szene, und die Arbeit der Schuelerin ist weg. Nachgemessen: ein Element vor
   * dem Einklappen, null danach — ebenso beim Ueberschreiten der 1024-px-Grenze.
   *
   * Deshalb steht die `Group` mit ihrem Arbeits-Panel jetzt immer und an
   * derselben Stelle, ohne `key`. Es aendert sich nur, was daneben liegt: das
   * Chat-Panel, die schmale Leiste oder das mobile Sheet.
   */
  const showDockedChat = chatOpen && !isMinimized && layout !== "mobile";

  return (
    <div
      ref={rootRef}
      className={[styles.surface, className].filter(Boolean).join(" ")}
      data-layout={layout}
      data-mode={effectiveMode}
      data-chat={chatOpen ? "open" : "closed"}
    >
      <Group
        id={`${persistenceKey}-group`}
        className={styles.group}
        orientation={isDesktop ? "horizontal" : "vertical"}
        defaultLayout={isDesktop ? horizontalLayout.defaultLayout : verticalLayout.defaultLayout}
        onLayoutChanged={
          isDesktop ? horizontalLayout.onLayoutChanged : verticalLayout.onLayoutChanged
        }
      >
        <Panel id="workspace" className={styles.workPanel} minSize={isDesktop ? "280px" : "160px"}>
          {children}
        </Panel>
        {showDockedChat ? (
          <>
            {/*
              Separator liefert role="separator", Fokusierbarkeit und
              Pfeiltasten-/Home-/End-Bedienung mit; die Optik kommt aus unserem CSS.
            */}
            <Separator
              className={styles.separator}
              aria-label={isDesktop ? t("chat.separator.width") : t("chat.separator.height")}
            />
            <Panel
              id="tutor-chat"
              className={styles.chatPanel}
              defaultSize={isDesktop ? "400px" : "45%"}
              minSize={isDesktop ? "320px" : "240px"}
              maxSize={isDesktop ? "560px" : "80%"}
            >
              {panel}
            </Panel>
          </>
        ) : null}
      </Group>

      {chatOpen && isMinimized ? (
        layout === "mobile" ? (
          <button type="button" className={styles.mobileOpenButton} onClick={expand} data-flow="chat">
            <span className={styles.statusDot} data-status={port.status} aria-hidden="true" />
            {openButtonLabel}
          </button>
        ) : (
          <button
            type="button"
            className={styles.rail}
            onClick={expand}
            aria-expanded={false}
            title={openButtonLabel}
            data-flow="chat"
          >
            <span className={styles.railChevron} aria-hidden="true">
              «
            </span>
            <span className={styles.statusDot} data-status={port.status} aria-hidden="true" />
            <span className={styles.railLabel}>{t("chat.rail.label")}</span>
            {isAnswering ? <span className={styles.railHint}>{t("chat.rail.answering")}</span> : null}
            <span className={styles.srOnly}>{openButtonLabel}</span>
          </button>
        )
      ) : null}

      {/* Mobil liegt der Chat bewusst UEBER der Arbeitsflaeche, nicht daneben. */}
      {chatOpen && !isMinimized && layout === "mobile" ? (
        <div className={styles.mobileSheet}>{panel}</div>
      ) : null}
    </div>
  );
}
