# Alertas por llamada

Cuando el agente bajo prueba falla (gate FAIL, tasa de error ≥ umbral, p95 > umbral o run `failed`), Zentral Agent llama al número de guardia y lee un resumen con las cifras reales del run. INCONCLUSIVE no llama. Cooldown por agente y motivo (`ALERT_COOLDOWN_SECONDS`) y tope global por hora (`ALERT_MAX_CALLS_PER_HOUR`). El número destino sale solo de `ALERT_TO_NUMBER` (E.164); ningún endpoint acepta un teléfono.

## Modos (`ALERT_MODE`)

| Modo | Qué hace | Variables necesarias |
| --- | --- | --- |
| `mock` (default) | No llama. Guarda en `alert_events` el texto que se habría dicho. | ninguna |
| `twilio_say` | Twilio lee el texto dos veces con voz Polly.Mia-Neural. | `ALERT_TO_NUMBER`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` |
| `twilio_eleven_tts` | ElevenLabs genera el mp3 y Twilio lo reproduce. Si falla el TTS, cae a `twilio_say`. | las de `twilio_say` + `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, `PUBLIC_BASE_URL` |
| `eleven_agent` | Llama un agente de ElevenLabs y puedes conversar sobre el incidente. | `ALERT_TO_NUMBER`, `ELEVENLABS_API_KEY`, `ELEVENLABS_AGENT_ID`, `ELEVENLABS_AGENT_PHONE_NUMBER_ID` |

Si el modo pedido está incompleto, se usa mock (o `twilio_say` si Twilio está completo) y `GET /api/v1/alerts/status` lista los nombres faltantes, nunca los valores. `PUBLIC_BASE_URL` es una URL pública hacia el API (por ejemplo ngrok) para que Twilio baje el mp3 de `/api/v1/alerts/audio/<uuid>.mp3`; el archivo se borra a los 15 minutos.

## Ensayar sin gastar

Deja `ALERT_MODE=mock`, corre la historia del Demo Lab y mira el bloque «Alerta de guardia» en Z-Gate o la tarjeta en Ajustes. Un segundo run igual dentro del cooldown queda `suppressed`.

## Twilio (cuenta trial)

1. Crea la cuenta en twilio.com y obtén un número en Phone Numbers → Buy a number (con el crédito trial). Ese es `TWILIO_FROM_NUMBER`.
2. En Phone Numbers → Verified Caller IDs verifica el número destino. Una cuenta trial solo llama a números verificados.
3. Copia Account SID y Auth Token desde la portada de la consola a `.env`. Nunca al repo.
4. En trial, al contestar suena un aviso de cuenta de prueba y pide presionar una tecla; después se lee el mensaje. Por eso el TwiML parte con una pausa.

## ElevenLabs Agents (`eleven_agent`)

1. Crea el agente en ElevenLabs → Agents, en español, con este prompt de sistema:
   > Eres el asistente de guardia de Zentral Agent. Resumen del incidente: {{incident_summary}}. Run: {{run_id}}. Responde preguntas breves sobre el incidente con estos datos; si no sabes algo, dilo; no inventes cifras.
   Primer mensaje sugerido: `Hola, te llamo de Zentral Agent. {{incident_summary}} ¿Quieres más detalle?`
2. Variables dinámicas que envía Zentral Agent: `incident_summary`, `run_id`, `agent_name`, `gate_result`, `error_rate_pct`, `p95_ms`, `failed_rules`, `chaos_type`.
3. Phone Numbers → Import number → Twilio: pega el número Twilio, Account SID y Auth Token, y asigna el agente. El ID del número importado es `ELEVENLABS_AGENT_PHONE_NUMBER_ID`; el ID del agente es `ELEVENLABS_AGENT_ID`.
4. Overrides (opcional): por defecto Zentral Agent no envía `conversation_config_override`. Si quieres que el primer mensaje sea el resumen exacto, activa en el agente Security → Overrides para «First message» y «Language» y define `ELEVENLABS_ALLOW_OVERRIDE=true`.

## Costos aproximados (diciembre 2026, verifica antes de usar)

- Twilio, llamada saliente a celular en Chile: unos US$0,075 por minuto; número local chileno US$7 al mes. Una alerta dura menos de un minuto.
- ElevenLabs Agents: US$0,08 por minuto de llamada más el LLM; la telefonía la cobra Twilio aparte.
- ElevenLabs TTS (Multilingual v2): del orden de US$0,10 por 1.000 caracteres; un resumen tiene ~300.
- `ALERT_MAX_CALLS_PER_HOUR=3` es el freno duro. La llamada de prueba de Ajustes respeta ese tope.

## Seguridad

Solo se llama a `api.twilio.com` y `api.elevenlabs.io` (hosts fijos). Logs y eventos muestran el número enmascarado (`+56•••••1234`). Los errores del proveedor se guardan sin claves ni números completos. Si existe `ZENTRIKS_API_TOKEN`, los POST de alertas exigen `Authorization: Bearer`. Los estados que reporta Zentral Agent son los del despacho (`ringing` = Twilio o ElevenLabs aceptaron la llamada); no hay webhook de fin de llamada.
