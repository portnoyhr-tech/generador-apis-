# Compartir tu app con un enlace (Render, gratis)

Con esto tu app deja de vivir solo en tu Mac y pasa a tener una URL pública
(`https://tu-app.onrender.com`) que puedes compartir. Con el **código de acceso**,
solo la usan las personas a quienes tú les das el código.

## Antes de empezar (una sola vez)
Necesitas dos cuentas gratis (yo no puedo crearlas por ti, son tuyas):
- GitHub → https://github.com  (para guardar el código)
- Render → https://render.com  (para hostearlo)

## Paso 1 — Sube la carpeta a GitHub
1. En github.com crea un repositorio nuevo (por ejemplo `generador-apis`), privado.
2. Sube todos los archivos de esta carpeta.
   El `.gitignore` ya evita que se suba tu `.env` — tus llaves NUNCA se publican.

## Paso 2 — Conéctalo en Render
1. En render.com → **New → Blueprint** y elige tu repositorio.
   (Render lee el archivo `render.yaml` y configura todo solo.)
   Si prefieres manual: **New → Web Service**, y usa:
   - Build:  `pip install -r requirements.txt`
   - Start:  `uvicorn main:app --host 0.0.0.0 --port $PORT`

## Paso 3 — Pon tus llaves y tu código de acceso (en Render, no en el código)
En Render, sección **Environment**, agrega estas variables:
- `GEMINI_API_KEY` = tu llave de Gemini
- `HUNTER_API_KEY` = tu llave de Hunter (si la usas)
- `PDL_API_KEY` = tu llave de PDL (si la usas)
- `ACCESS_CODE` = una clave que tú inventes (ej. `hallwave-2026`)

El `ACCESS_CODE` es la llave para compartir: sin él, la app queda abierta a
cualquiera con el enlace. Con él, solo entra quien tenga el código.

## Paso 4 — Comparte
Render te da una URL. Compártela **junto con el código** solo a tus personas:
> "Entra a https://tu-app.onrender.com y usa el código: hallwave-2026"

La primera vez que alguien intente crear/buscar, la app le pedirá el código.

## Notas honestas
- Plan gratis de Render: la app se "duerme" tras 15 min sin uso; la primera
  visita tarda ~30s en despertar. Normal.
- Todos comparten TUS créditos gratis (Hunter 50/mes, PDL 100/mes). Si muchos
  la usan, se agotan rápido. El código de acceso te ayuda a controlar quién entra.
- Para datos de candidatos (PII), recuerda: no uses tiers gratuitos; enruta por
  Bedrock (`"privado": true`).
