import { useEffect, useState } from "react";
import { API_KEY_STORAGE, AUTH_REQUIRED_EVENT, storedApiKey } from "../api/client";
import { useI18n } from "../i18n/I18n";
import { Button, controlClass } from "./ui";

/** Pantalla mínima para ingresar una API key cuando el backend responde 401 (API_AUTH=all). */
export function ApiKeyGate() {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener(AUTH_REQUIRED_EVENT, show);
    return () => window.removeEventListener(AUTH_REQUIRED_EVENT, show);
  }, []);
  if (!open) return null;
  const save = (key: string | null) => {
    try {
      if (key) window.localStorage.setItem(API_KEY_STORAGE, key);
      else window.localStorage.removeItem(API_KEY_STORAGE);
    } catch {
      /* almacenamiento no disponible */
    }
    window.location.reload();
  };
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4" role="dialog" aria-modal="true" aria-label={t.apiKey.title}>
      <form
        className="w-full max-w-md space-y-3 rounded-2xl border border-line bg-white p-5 shadow-lg"
        onSubmit={(event) => {
          event.preventDefault();
          if (value.trim()) save(value.trim());
        }}
      >
        <h2 className="font-display text-xl font-semibold">{t.apiKey.title}</h2>
        <p className="text-sm text-muted">{t.apiKey.body}</p>
        <input className={controlClass} type="password" autoComplete="off" placeholder={t.apiKey.placeholder} value={value} onChange={(event) => setValue(event.target.value)} />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={!value.trim()}>{t.apiKey.save}</Button>
          {storedApiKey() ? <Button type="button" variant="ghost" onClick={() => save(null)}>{t.apiKey.forget}</Button> : null}
        </div>
      </form>
    </div>
  );
}
