import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { en, es, type Dictionary } from "./dictionary";

export type Lang = "es" | "en";

const I18nContext = createContext<{ lang: Lang; setLang: (lang: Lang) => void; t: Dictionary }>({
  lang: "es",
  setLang: () => undefined,
  t: es,
});

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => (localStorage.getItem("zentriks.lang") === "en" ? "en" : "es"));
  const setLang = (next: Lang) => {
    localStorage.setItem("zentriks.lang", next);
    setLangState(next);
  };
  useEffect(() => {
    document.documentElement.lang = lang === "en" ? "en" : "es";
  }, [lang]);
  return <I18nContext.Provider value={{ lang, setLang, t: lang === "en" ? en : es }}>{children}</I18nContext.Provider>;
}

export function useI18n() {
  return useContext(I18nContext);
}
