# Sprint — claridad de la consola

Feedback: en Resumen, Demo Lab, Ejecuciones y el resto no se entendía para qué sirve cada vista.

## Dentro

- Recuadro «Para qué sirve» + «Qué puedes hacer aquí» en todas las rutas de `/app`.
- Textos en español llano (sin jerga tipo baseline, chaos, ramp-up, throughput).
- Hint bajo los campos de agentes, escenarios, Z-Stress, Z-Chaos, Gate y Compare.
- Mapa de vistas en Resumen con un enlace y una línea por pantalla.
- Filtros y opciones del historial con etiquetas legibles (En curso, Cantidad fija, etc.).
- Shell previa: menú plegable, breadcrumbs, selector de agente, avisos y filtros de fechas.
- `PLAN.md` y `EXECUTION_LOG.md` en la raíz apuntan a `docs/internal/`.

## Fuera

- Llamada real a un LLM. No hay `LLM_API_KEY`.
- Llamada real de Twilio o ElevenLabs. Las alertas siguen en mock.
- Chromium de Playwright no se descargó (timeout de red). El paquete `@playwright/test` sí está.
- Workers, SSO, OTLP, billing y multi-tenant. Roadmap del prompt.
