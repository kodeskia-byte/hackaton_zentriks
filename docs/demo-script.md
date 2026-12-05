# Guion de 3 minutos

Declarar al inicio que la demo es determinista y que los números salen de la ejecución en vivo.

- 0:00 Problema: un HTTP 200 puede traer un estado de pedido incorrecto. Un agente que pasa la demo puede caerse cuando una herramienta falla.
- 0:20 Abrir Demo Lab y pulsar «Correr historia completa» (baseline → chaos → recovery con el motor real).
- 0:40 Mientras corre: baseline sin fallos; chaos inyecta HTTP 500 en tools-demo sobre el agente frágil; recovery repite la misma config de chaos con el agente resiliente.
- 1:10 Leer el gate de cada paso en pantalla: chaos en FAIL, recovery en PASS.
- 1:25 Z-Compare se abre solo con chaos como base y recovery como candidato. Leer el delta de éxito funcional que muestra la tabla: misma config de chaos, distinto agente.
- 1:55 Desde Ejecuciones abrir el run de chaos y una traza de `order_status`: span de `get_order` con `chaos=http_500` y evaluación funcional en fail.
- 2:20 Terminal: `zentriks gate --agent demo-fragile --scenarios order_status,inventory,order_missing --chaos http_500:0.3 --policy examples/gate_policy.json` sale con código 1; con `demo-resilient` sale con 0. Es el paso de CI de `.github/workflows/zentriks-gate.yml`.
- 2:45 Cierre: para un agente real basta apuntar sus herramientas al chaos-proxy. Es infraestructura para medir agentes, no una certificación.

Tras el gate FAIL de chaos, suena el teléfono con el resumen: dejar que se escuche unos segundos y mostrar el chip «Alerta enviada» en el run.
Si la red o la llamada fallan, decirlo y abrir Ajustes → «Alertas por llamada» o Z-Gate: el evento en modo mock muestra el texto exacto que se habría dicho.
Tener a mano una grabación de una llamada real ensayada para reproducirla si no hay señal.

No fijar un porcentaje en el pitch. Leer el valor que muestra la pantalla.
Si no hay `LLM_API_KEY`, decir que el modo LLM no está configurado. No presentarlo como un modelo.
