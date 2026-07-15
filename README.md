# Generador de APIs

Una app que **crea y sirve endpoints segun la necesidad**, gratis. Describes lo que
quieres, la app genera la especificacion y la publica como API viva. Por debajo enruta
a proveedores con tier gratuito (Gemini, Groq) con *fallback* automatico.

## Como funciona (3 capas)

1. **Registro** (`registry.json`): la lista de endpoints. Cada uno es una "necesidad".
2. **Router dinamico** (`main.py`): monta cada definicion del registro como endpoint POST.
3. **Proveedores**: enruta la llamada; si uno da 429, reintenta en el siguiente.

## Correr en local

```bash
pip install -r requirements.txt
cp .env.example .env        # y pega tus llaves gratis
uvicorn main:app --reload
```

Abre la documentacion interactiva: http://localhost:8000/docs

## Usar los endpoints de ejemplo

```bash
curl -X POST http://localhost:8000/resumir \
  -H "Content-Type: application/json" \
  -d '{"texto": "pega aqui un texto largo..."}'
```

## Generar una API nueva (el corazon)

```bash
curl -X POST http://localhost:8000/generar \
  -H "Content-Type: application/json" \
  -d '{"descripcion": "un endpoint que reciba una descripcion de vacante y devuelva 5 preguntas de entrevista"}'
```

La app crea la spec, la guarda en `registry.json` y **monta el endpoint en vivo**.
Aparece de inmediato en `/docs`. (Si algo no refresca, reinicia el servidor.)

## Agregar una API a mano

Edita `registry.json` y añade un objeto con: `ruta`, `descripcion`,
`prompt_template` (usa `{campo}` para variables), `entrada`, `proveedores`, `privado`.

## Privacidad (importante para datos de candidatos)

Los tiers gratuitos pueden entrenar con tus prompts. Para PII marca `"privado": true`
en la spec: eso enruta a la opcion local (Ollama). Para produccion, reemplaza
`call_ollama` en `main.py` por una llamada a **Bedrock** y listo.

## Desplegar gratis

- **Google Cloud Run**: escala a cero, tier gratuito generoso. Recomendado.
- **Render** o **Hugging Face Spaces**: mas simple para arrancar (Render se duerme tras inactividad).

En cualquiera: sube el repo, define las variables de entorno (`GEMINI_API_KEY`, `GROQ_API_KEY`)
y expon el puerto. Luego llamas la API desde n8n con el nodo HTTP Request.
