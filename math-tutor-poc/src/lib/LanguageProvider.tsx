import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import {
  DEFAULT_LANGUAGE,
  LANGUAGES,
  STRINGS,
  interpolate,
  type Language,
  type LanguageEntry,
  type Translate,
} from "./i18n";

type LanguageValue = {
  language: Language;
  entry: LanguageEntry;
  setLanguage: (language: Language) => void;
  t: Translate;
};

const LanguageContext = createContext<LanguageValue | null>(null);

/** Haelt die Sprachwahl. Bewusst ohne Speicherung — der Prototyp persistiert nichts. */
export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>(DEFAULT_LANGUAGE);

  const value = useMemo<LanguageValue>(() => {
    /*
     * Der Rueckfall geht auf die Vorgabesprache, nicht auf `LANGUAGES[0]`.
     * Unerreichbar, solange `Language` genau die Kuerzel der Liste ist — aber ein
     * Index waere ein zweiter, stiller Sprachstandard neben `DEFAULT_LANGUAGE`,
     * und seit Auftrag 36 waere das ein Rueckfall nach Deutsch.
     */
    const entry =
      LANGUAGES.find((item) => item.code === language) ??
      LANGUAGES.find((item) => item.code === DEFAULT_LANGUAGE)!;
    return {
      language,
      entry,
      setLanguage,
      // Faellt eine Uebersetzung aus, ist der Schluessel selbst besser sichtbar
      // als ein leerer Text.
      t: (key, values) =>
        interpolate(STRINGS[language][key] ?? STRINGS[DEFAULT_LANGUAGE][key] ?? key, values),
    };
  }, [language]);

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components -- Hooks gehoeren zum Provider.
export function useI18n(): LanguageValue {
  const value = useContext(LanguageContext);
  if (!value) throw new Error("useI18n must be used inside a <LanguageProvider>.");
  return value;
}

/** Nur der Uebersetzer, fuer Komponenten ohne Interesse an der Sprachwahl. */
// eslint-disable-next-line react-refresh/only-export-components -- siehe oben.
export function useT(): Translate {
  return useI18n().t;
}
