# Limitaciones

- Hasta `MAX_ACTIVE_RUNS` runs a la vez (3 por defecto) en un solo proceso runner; el siguiente recibe 409. Los flujos Playwright siguen siendo de a uno (lock en `data/flows.lock`).
- Sin login. El modo local no debe publicarse en internet.
- Chaos: el runner manda el chaos en el payload de `/invoke`; un agente externo tiene que leerlo y aplicarlo él mismo (el sitio dummy lo hace). Para agentes que no lo implementan está el chaos-proxy (`/api/v1/chaos-proxy`).
- La suite de inyección controlada asume un agente de soporte de tienda con tools sensibles (como el dummy); contra otro agente sus `expected` no son comparables. No hay campo `inject` separado en el payload: los ataques viajan en `input.message`.
- `fixed_count` reparte las tareas entre escenarios con un hash estable: con pocas tareas puede no tocar todos los escenarios de la suite (por eso el default es 16 tareas para 8 escenarios).
- `compare` advierte «El agente no coincide» al comparar frágil contra resiliente: es esperado en la demo (misma config de chaos, distinto agente).
- El modo LLM existe en el código y se niega con "LLM no configurado" si no hay clave. No se ejecutó una llamada real en esta entrega.
- Sin workers distribuidos, OTLP, SSO, billing ni multi-tenant.
- El logo geométrico es una marca temporal de la consola, no el logotipo corporativo de Zentral Agent.
- La paleta sigue zentriks.cl (fondo hielo, tinta `#06163B`, acento `#1B17FF`) en lugar del tema oscuro del prompt maestro.
- Flujos Playwright: `external_readonly_login` quedó pendiente de ejecución manual con credenciales reales (los selectores del área privada y del botón de logout no se pudieron confirmar sin sesión). Un run de flujo se repite con «Re-ejecutar» (detalle del run o historial de la Terminal), que vuelve a correr el YAML. El rate limit por dominio vive en `data/flows-rate.json` de la máquina que ejecuta el runner.
- API keys: con `API_AUTH=all` el WebSocket de runs no exige key (la consola vuelve a leer por REST) y las miniaturas de los flujos (`<img>`) no envían la cabecera, así que no se ven en ese modo. El rate limit por clave es en memoria (se reinicia con el proceso).
- Intranet: las imágenes no se construyeron ni se instaló el paquete en este entorno (sin daemon de Docker); se validaron `docker compose config`, `shellcheck`, el parseo de los `.ps1` y la lógica de `install.sh`/`install.ps1` con `docker` simulado. En Windows la IP LAN se detecta con `Get-NetIPAddress`; si no aparece, agrégala a `CORS_ORIGINS` a mano. Los flujos Playwright no van en el paquete (requieren descargar Chromium).

