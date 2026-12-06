import { describe, expect, it } from "vitest";
import { intent, isUserSpeech } from "./turnTaking";

const agent = "El éxito funcional promedio fue de 8 %. Z-Gate bloqueó 12 de las 17 ejecuciones porque la latencia p95 superó el umbral.";

describe("isUserSpeech", () => {
  it("ignora el eco del agente", () => {
    expect(isUserSpeech("el éxito funcional promedio", agent)).toBe(false);
    expect(isUserSpeech("bloqueó 12 de las 17 ejecuciones", agent)).toBe(false);
  });

  it("detecta a la persona hablando encima", () => {
    expect(isUserSpeech("cuál fue la causa", agent)).toBe(true);
    expect(isUserSpeech("y qué pasó con chaos", agent)).toBe(true);
  });

  it("una palabra de corte alcanza", () => {
    expect(isUserSpeech("espera", agent)).toBe(true);
    expect(isUserSpeech("perdón", agent)).toBe(true);
  });

  it("sin agente hablando, cualquier frase es de la persona", () => {
    expect(isUserSpeech("hola cómo estás", "")).toBe(true);
  });
});

describe("intent", () => {
  it("entiende pedidos de seguir", () => {
    expect(intent("continúa", false)).toBe("resume");
    expect(intent("Sí, sigue por favor", false)).toBe("resume");
    expect(intent("ok puedes continuar", false)).toBe("resume");
    expect(intent("dale", true)).toBe("resume");
  });

  it("no confunde una pregunta con seguir", () => {
    expect(intent("¿Por qué sigue fallando el gate?", false)).toBe("other");
    expect(intent("dale", false)).toBe("other");
  });

  it("espera y no", () => {
    expect(intent("espera", false)).toBe("hold");
    expect(intent("un momento", false)).toBe("hold");
    expect(intent("no, gracias", true)).toBe("decline");
    expect(intent("no", false)).toBe("other");
  });
});
