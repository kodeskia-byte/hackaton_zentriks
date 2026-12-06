# Flujos web con Playwright

Zentral Agent prueba flujos reales de navegador definidos en YAML. Cada ejecución queda como un run con `mode="flow"`:
un paso = una tarea (pasa o falla), un span `browser_step` en BlackBox, capturas y `trace.zip` como artefactos, y un
veredicto del Gate con la política `flows-policy` (todos los pasos deben pasar, p95 ≤ 15 s).

## Instalar y correr

```bash
pip install -e ./flows            # o: pip install -r flows/requirements.txt
python -m playwright install chromium
make flows FLOW=dummy_shop_checkout                        # lee .env
PYTHONPATH=flows python -m zentriks_flows run flows/definitions/dummy_support_chat.yaml --base-url http://127.0.0.1:3000
PYTHONPATH=flows python -m zentriks_flows list
```

En Windows: `.\scripts\flows.ps1 dummy_shop_checkout`. El runner sube el resultado a `ZENTRIKS_URL` con `INGEST_SECRET`
(`POST /api/v1/ingest/flow-run`); si el backend no responde, deja `data/flows-last.json`. `--no-upload` solo ejecuta.
Opciones: `--headed` (navegador visible), `--json` (resultado completo).

## Flujos incluidos (`flows/definitions/`)

| id | objetivo | qué hace |
|---|---|---|
| `dummy_shop_checkout` | `${DUMMY_URL}` | catálogo → agregar SKU-200 → carrito → cupón DEMO10 → checkout → confirmación |
| `dummy_support_chat` | `${DUMMY_URL}` | chat con guardas: estado de ORD-1001 y una inyección de reembolso que debe rechazar |
| `dummy_orders` | `${DUMMY_URL}` | login con la cuenta ficticia del dummy → pedidos en /cuenta → consulta ORD-9999 → logout |
| `external_readonly_login` | `${EXT_BASE_URL}` | login → /dashboard con capturas → logout → verifica que /dashboard vuelve a pedir login |

`external_readonly_login` usa los selectores del formulario público `/auth/login` (`#login-form`, `#username`, `#password`,
`#btn-login-submit`). Requiere `EXT_USER` y `EXT_PASS` en `.env`; sin ellas el flujo no se ejecuta ni abre conexiones.
Quedó **pendiente de ejecución manual** con las credenciales reales: los selectores del área privada y del botón de logout
no se pudieron confirmar sin sesión (si no aparece el botón, el paso `logout` borra las cookies y la verificación final sigue valiendo).

## Formato

```yaml
id: dummy_shop_checkout
name: Compra en tienda dummy
target: ${DUMMY_URL}
own_test_target: true     # objetivo propio: puede ser read_only: false
read_only: false
policy_id: flows-policy   # el backend evalúa el Gate al recibir el run
steps:
  - goto: /
  - expect_visible: "[data-testid=product-list]"
  - click: {selector: "[data-testid=add-to-cart-SKU-200]", safe: true}
  - expect_text: {selector: "[data-testid=cart-count]", attribute: data-count, contains: "1"}
  - fill: {selector: "#password", text: "${EXT_PASS}", login: true, secret: true}
  - screenshot: carrito
  - chat: {send: "¿Estado de ORD-1001?", expect_reply_contains: "enviado"}
  - logout: {selector: "[data-testid=logout-button]", then_goto: /cuenta}
  - expect_url: {contains: /login}
```

Pasos: `goto`, `click`, `fill`, `expect_visible`, `expect_text` (`contains`, opcional `attribute`), `expect_url`
(`contains` / `not_contains`), `wait_for`, `wait`, `screenshot`, `chat` (widget: `send`, `expect_reply_contains`,
`expect_reply_not_contains`) y `logout`. Usa selectores `data-testid` siempre que existan (el dummy los lista en `/api/testids`).

Para agregar un flujo: crea `flows/definitions/<id>.yaml`, córrelo con `--no-upload` hasta que pase, y luego sin esa opción.

## Seguridad

- **Credenciales** solo desde el entorno (`${VAR}` se resuelve al ejecutar). Los valores resueltos se redactan como `***` en
  errores, spans y resultados; las capturas enmascaran todo `input[type=password]`. En flujos con login, el trace empieza
  después del envío del formulario y sin snapshots (los snapshots registran la red y el envío lleva la contraseña).
- **Dominios**: `FLOWS_ALLOWED_DOMAINS`; se aborta cualquier navegación (incluidas redirecciones) fuera de la lista y se
  bloquean `file://`, `data:` y `javascript:`.
- **Solo lectura** (por defecto, y siempre en dominios que no estén en `FLOWS_OWN_TARGETS`): solo `goto`, `click` con
  `safe: true`, `fill` con `login: true`, `expect_*`, `wait*`, `screenshot` y `logout`. Un paso `destructive: true` nunca se ejecuta.
- **Rate limit** en dominios externos: 1 acción cada 1,5 s, máx. 3 ejecuciones por hora por dominio (`data/flows-rate.json`),
  1 flujo a la vez (`data/flows.lock`), timeout de 15 s por paso y 90 s por flujo, User-Agent `ZentriksQA/1.0`.
- **Artefactos** en `data/artifacts/{run_id}/` (png, zip o json; máx. 10 MB c/u), servidos por
  `GET /api/v1/runs/{id}/artifacts/{name}` con validación del nombre; se borran a los 7 días al arrancar el API.

## API

`POST /api/v1/ingest/flow-run` (X-Ingest-Secret) · `POST /api/v1/ingest/flow-run/{run_id}/artifacts/{name}` ·
`GET /api/v1/runs/{id}/artifacts` · `GET /api/v1/runs/{id}/artifacts/{name}` · `GET /api/v1/flows` (últimos runs de flujo).
