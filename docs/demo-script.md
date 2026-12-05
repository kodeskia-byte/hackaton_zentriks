# Guion de 3 minutos

Declarar al inicio que la demo es determinista y que los números salen de la ejecución en vivo.

- 0:00 Problema: un HTTP 200 puede traer un estado de pedido incorrecto.
- 0:30 Landing en `/` y abrir Demo Lab.
- 0:55 Ejecutar baseline y chaos, o abrir runs ya terminados y decir que son historial medido.
- 1:25 Abrir una traza de `order_status`: span de `get_order` en error y evaluación funcional en fail.
- 1:55 Ejecutar recovery y comparar baseline o chaos contra recovery.
- 2:25 Mostrar el gate y el comando `python scripts/gate.py --run-id ID --policy examples/gate_policy.json`.
- 2:45 Cierre: es infraestructura para medir agentes, no una certificación.

No fijar un porcentaje en el pitch. Leer el valor que muestra la pantalla.
Si no hay `LLM_API_KEY`, decir que el modo LLM no está configurado. No presentarlo como un modelo.
