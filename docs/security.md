# Seguridad

- Puertos publicados en 127.0.0.1.
- Allowlist de hosts en el servidor. Se bloquean metadata, link-local y redirecciones.
- No se guardan cabeceras Authorization, cookies ni API keys. `secret_ref` es el nombre de una variable de entorno.
- Los cuerpos se redactan de forma recursiva antes de persistir.
- El CSV antepone una comilla a celdas que empiezan por `=`, `+`, `-` o `@`.
- El replay rechaza escenarios que no estén marcados `read_only`.
- El reset del Demo Lab exige `confirm: true` y solo borra runs con `demo=true`.
- Para rotar el secreto local, cambia `INGEST_SECRET` en `.env` y reinicia backend y agent-demo. No lo pongas en el frontend.

Antes de cualquier despliegue público harían falta autenticación, aislamiento y rate limiting. Esta entrega no los incluye.
