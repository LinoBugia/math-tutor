import type { ChangeEvent } from "react";
import { LANGUAGES, type Language } from "../lib/i18n";
import { useI18n } from "../lib/LanguageProvider";

/** Sprachwahl fuer die Kopfzeile. Weitere Sprachen kommen allein aus LANGUAGES. */
export function LanguagePicker() {
  const { language, setLanguage, t } = useI18n();

  return (
    <label className="language-picker" title={t("language.label")}>
      <span className="language-picker__label">{t("language.label")}</span>
      <select
        className="language-picker__select"
        value={language}
        onChange={(event: ChangeEvent<HTMLSelectElement>) =>
          setLanguage(event.target.value as Language)
        }
      >
        {LANGUAGES.map((item) => (
          <option key={item.code} value={item.code}>
            {item.label}
          </option>
        ))}
      </select>
    </label>
  );
}
