// Turnos de palabra en la sala de agentes: distinguir a la persona del eco del agente
// y entender si pide que el agente siga, que espere o que no siga.

export function words(text: string): string[] {
  return text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9\s]/g, " ")
    .split(/\s+/)
    .filter(Boolean);
}

const STOP = /\b(espera|espere|esperen|pera|para|pare|paren|alto|stop|momento|segundo|perdon|disculpa|disculpe|disculpen|callate|silencio|oye|oiga|pregunta|consulta)\b/;
const RESUME = /^((si|dale|ok|okay|vale|bueno|bien|no|perfecto|gracias|entendido|listo|ya|claro)\s+)*(por favor\s+)?(continua|continue|continuen|continuar|sigue|segui|siga|sigan|seguir|sigamos|continuemos|prosigue|adelante|puedes seguir|podes seguir|puedes continuar|podes continuar)\b/;
const YES = /^(si|dale|ok|okay|vale|claro|bueno|perfecto|por favor|de una|obvio)\b/;
const NO = /^(no|nop|ya esta|esta bien asi|nada mas)\b/;

/**
 * ¿Lo que oyó el micrófono es la persona o el agente que se escucha a sí mismo por el parlante?
 * Se cuentan las palabras con contenido (3+ letras) que el agente no acaba de decir.
 */
export function isUserSpeech(heard: string, agentText: string): boolean {
  const said = new Set(words(agentText));
  const content = words(heard).filter((word) => word.length >= 3 || STOP.test(word));
  if (!content.length) return false;
  const foreign = content.filter((word) => !said.has(word));
  if (!foreign.length) return false;
  if (STOP.test(foreign.join(" "))) return true;
  return foreign.length >= 2 && foreign.length / content.length >= 0.5;
}

/**
 * Qué quiso decir la persona con una frase corta.
 * resume = "continuá", "sí, seguí"; hold = "esperá", "un momento"; decline = "no" (solo si se le preguntó "¿sigo?").
 */
export function intent(text: string, askedToResume: boolean): "resume" | "hold" | "decline" | "other" {
  const list = words(text);
  const joined = list.join(" ");
  if (!list.length) return "other";
  if (list.length <= 6 && RESUME.test(joined)) return "resume";
  if (askedToResume && list.length <= 4 && YES.test(joined)) return "resume";
  if (askedToResume && list.length <= 5 && NO.test(joined)) return "decline";
  if (list.length <= 3 && STOP.test(joined)) return "hold";
  return "other";
}

export function pick<T>(items: T[]): T {
  return items[Math.floor(Math.random() * items.length)];
}
