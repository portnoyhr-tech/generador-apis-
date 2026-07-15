import os
import json
import re
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Body, HTTPException

load_dotenv()

BASE = Path(__file__).parent
REGISTRY_PATH = BASE / "registry.json"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.1")

app = FastAPI(
    title="Generador de APIs",
    description="Crea endpoints gratis segun la necesidad, con fallback entre proveedores.",
)


# ---------- Proveedores (todos con tier gratuito) ----------
async def call_gemini(prompt: str) -> str:
    if not GEMINI_API_KEY:
        raise RuntimeError("Falta GEMINI_API_KEY")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    )
    body = {"contents": [{"parts": [{"text": prompt}]}]}
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(url, json=body)
        r.raise_for_status()
        data = r.json()
    return data["candidates"][0]["content"]["parts"][0]["text"]


async def call_groq(prompt: str) -> str:
    if not GROQ_API_KEY:
        raise RuntimeError("Falta GROQ_API_KEY")
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}"}
    body = {"model": GROQ_MODEL, "messages": [{"role": "user", "content": prompt}]}
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(url, headers=headers, json=body)
        r.raise_for_status()
        data = r.json()
    return data["choices"][0]["message"]["content"]


async def call_ollama(prompt: str) -> str:
    # Opcion PRIVADA/local. Para datos de candidatos, reemplaza esto por Bedrock.
    url = f"{OLLAMA_BASE_URL}/chat/completions"
    body = {"model": OLLAMA_MODEL, "messages": [{"role": "user", "content": prompt}]}
    async with httpx.AsyncClient(timeout=120) as c:
        r = await c.post(url, json=body)
        r.raise_for_status()
        data = r.json()
    return data["choices"][0]["message"]["content"]


PROVEEDORES = {"gemini": call_gemini, "groq": call_groq, "ollama": call_ollama}


async def run_task(spec: dict, prompt: str) -> str:
    # Datos sensibles (PII de candidatos): forzar proveedor privado.
    if spec.get("privado"):
        cadena = ["ollama"]
    else:
        cadena = spec.get("proveedores") or ["gemini", "groq"]
    errores = []
    for nombre in cadena:
        fn = PROVEEDORES.get(nombre)
        if not fn:
            errores.append(f"{nombre}: proveedor desconocido")
            continue
        try:
            return await fn(prompt)
        except Exception as e:  # fallback al siguiente proveedor
            errores.append(f"{nombre}: {e}")
    raise HTTPException(502, {"error": "Todos los proveedores fallaron", "detalle": errores})


# ---------- Registro dinamico de endpoints ----------
def cargar_registry() -> dict:
    if REGISTRY_PATH.exists():
        return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    return {"endpoints": []}


def guardar_registry(reg: dict):
    REGISTRY_PATH.write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")


def render_prompt(spec: dict, payload: dict) -> str:
    prompt = spec["prompt_template"]
    for campo in spec.get("entrada", []):
        prompt = prompt.replace("{" + campo + "}", str(payload.get(campo, "")))
    return prompt


def make_handler(spec: dict):
    async def handler(payload: dict = Body(...)):
        faltantes = [c for c in spec.get("entrada", []) if c not in payload]
        if faltantes:
            raise HTTPException(422, f"Faltan campos: {faltantes}")
        prompt = render_prompt(spec, payload)
        resultado = await run_task(spec, prompt)
        return {"ruta": spec["ruta"], "resultado": resultado}

    return handler


def montar(spec: dict):
    # Quita una ruta previa con el mismo path (util al regenerar).
    app.router.routes = [
        r for r in app.router.routes if getattr(r, "path", None) != spec["ruta"]
    ]
    app.add_api_route(
        spec["ruta"],
        make_handler(spec),
        methods=["POST"],
        summary=spec.get("descripcion", spec["ruta"]),
        tags=["APIs generadas"],
    )


registry = cargar_registry()
for _spec in registry["endpoints"]:
    montar(_spec)


# ---------- Meta-endpoints ----------
@app.get("/salud", tags=["meta"])
def salud():
    return {"ok": True, "apis": [e["ruta"] for e in registry["endpoints"]]}


@app.get("/apis", tags=["meta"])
def listar():
    return registry["endpoints"]


def _extraer_json(texto: str) -> str:
    texto = texto.strip()
    texto = re.sub(r"^```(json)?", "", texto).strip()
    texto = re.sub(r"```$", "", texto).strip()
    m = re.search(r"\{.*\}", texto, re.DOTALL)
    return m.group(0) if m else texto


META_PROMPT = """Eres un generador de especificaciones para una API.
A partir de la NECESIDAD del usuario, devuelve SOLO un objeto JSON valido (sin texto extra) con esta forma:
{
  "ruta": "/algo",
  "descripcion": "que hace el endpoint",
  "prompt_template": "instruccion usando {campo} para cada variable",
  "entrada": ["campo1", "campo2"],
  "proveedores": ["gemini", "groq"],
  "privado": false
}
Reglas: la ruta empieza con /. En prompt_template usa {campo} solo para las variables de entrada.
Marca privado=true SOLO si la necesidad menciona datos personales o sensibles.
NECESIDAD: <<<NECESIDAD>>>"""


@app.post("/generar", tags=["meta"])
async def generar(body: dict = Body(...)):
    necesidad = body.get("descripcion") or body.get("necesidad")
    if not necesidad:
        raise HTTPException(422, "Envia {'descripcion': '...'} con lo que necesitas.")
    prompt = META_PROMPT.replace("<<<NECESIDAD>>>", str(necesidad))
    crudo = await run_task({"proveedores": ["gemini", "groq"], "privado": False}, prompt)
    try:
        spec = json.loads(_extraer_json(crudo))
    except Exception as e:
        raise HTTPException(
            502, {"error": "No se pudo parsear la spec", "crudo": crudo, "detalle": str(e)}
        )
    if not body.get("crear", True):
        return {"propuesta": spec}
    _guardar_y_montar(spec)
    return {
        "creado": spec,
        "prueba": f"POST {spec['ruta']} con {{{', '.join(spec.get('entrada', []))}}}",
    }


# ---------- Conectores de DATOS (tipo Apollo) ----------
import conectores


@app.post("/buscar-correo", tags=["conectores de datos"],
          summary="Encuentra el correo de una persona por nombre + empresa (Hunter)")
async def buscar_correo(payload: dict = Body(...)):
    nombre = payload.get("nombre")
    empresa = payload.get("empresa")
    if not nombre or not empresa:
        raise HTTPException(422, "Envia {'nombre': 'Ada Lovelace', 'empresa': 'acme.com'}")
    try:
        return await conectores.hunter_buscar_email(nombre, empresa)
    except conectores.ConectorError as e:
        raise HTTPException(400, str(e))


@app.post("/enriquecer-lista", tags=["conectores de datos"],
          summary="Enriquece una lista de contactos (nombre+empresa -> correo)")
async def enriquecer_lista(payload: dict = Body(...)):
    contactos = payload.get("contactos")
    if not isinstance(contactos, list) or not contactos:
        raise HTTPException(422, "Envia {'contactos': [{'nombre': '...', 'empresa': '...'}, ...]}")
    try:
        return await conectores.hunter_enriquecer_lista(contactos)
    except conectores.ConectorError as e:
        raise HTTPException(400, str(e))


@app.post("/buscar-persona", tags=["conectores de datos"],
          summary="Busqueda unificada: correo + telefono + perfil (Hunter + PDL waterfall)")
async def buscar_persona(payload: dict = Body(...)):
    nombre = payload.get("nombre")
    empresa = payload.get("empresa")
    pais = payload.get("pais", "")
    if not nombre or not empresa:
        raise HTTPException(422, "Envia {'nombre': 'Ada Lovelace', 'empresa': 'acme.com', 'pais': 'Colombia' (opcional)}")

    resultado = {"nombre": nombre, "empresa": empresa}

    # Fuente 1: correo verificado (Hunter)
    try:
        h = await conectores.hunter_buscar_email(nombre, empresa)
        resultado["email"] = h.get("email")
        resultado["email_confianza"] = h.get("confianza")
    except conectores.ConectorError as e:
        resultado["email_error"] = str(e)

    # Fuente 2: telefono + perfil (PDL)
    try:
        p = await conectores.pdl_enriquecer(nombre, empresa, pais)
        if p.get("encontrado"):
            resultado["telefonos"] = p.get("telefonos")
            resultado["cargo"] = p.get("cargo")
            resultado["linkedin"] = p.get("linkedin")
            resultado["ubicacion"] = p.get("ubicacion")
            resultado["empresa_actual"] = p.get("empresa_actual")
            resultado["match_confianza"] = p.get("likelihood")
            # si Hunter no dio correo, usamos el de PDL como respaldo
            if not resultado.get("email") and p.get("correos"):
                resultado["email"] = p["correos"][0]
        else:
            resultado["perfil"] = "PDL no encontro coincidencia"
    except conectores.ConectorError as e:
        resultado["perfil_error"] = str(e)

    return resultado


@app.get("/estado", tags=["meta"],
         summary="Revisa que tus llaves esten bien configuradas (diagnostico)")
async def estado():
    return {
        "gemini (APIs de razonamiento)": await conectores.validar_gemini(),
        "hunter (buscar correos)": await conectores.validar_hunter(),
        "pdl (telefono y perfil)": await conectores.validar_pdl(),
    }


# ---------- Asistente: dime tu necesidad y te digo que API usar ----------
from fastapi.responses import HTMLResponse

CAPACIDADES = [
    {
        "id": "correo",
        "palabras": ["correo", "email", "mail", "e-mail", "contacto", "buscar persona"],
        "titulo": "Encontrar correos",
        "proveedor": "Hunter",
        "para_que": "Encuentra el correo de trabajo de una persona por su nombre + empresa.",
        "tier": "50 gratis al mes, sin tarjeta",
        "enlace": "https://hunter.io/api-keys",
        "env": "HUNTER_API_KEY",
        "endpoint": "/buscar-correo",
        "validar": "hunter",
    },
    {
        "id": "telefono",
        "palabras": ["telefono", "teléfono", "celular", "movil", "móvil", "phone",
                     "numero", "número", "llamar", "linkedin", "perfil", "enriquecer"],
        "titulo": "Teléfono + perfil (LinkedIn, cargo, ubicación)",
        "proveedor": "People Data Labs (PDL)",
        "para_que": "Trae teléfono, cargo, LinkedIn y ubicación cuando existen en su base.",
        "tier": "100 gratis al mes, sin tarjeta",
        "enlace": "https://dashboard.peopledatalabs.com",
        "env": "PDL_API_KEY",
        "endpoint": "/buscar-persona",
        "validar": "pdl",
    },
    {
        "id": "texto",
        "palabras": ["resumir", "resumen", "clasificar", "extraer", "redactar", "texto",
                     "preguntas", "entrevista", "cv", "analizar", "escribir", "generar"],
        "titulo": "Procesar texto con IA (resumir, clasificar, extraer, redactar)",
        "proveedor": "Gemini",
        "para_que": "APIs de razonamiento: resumir, clasificar CVs, extraer datos, redactar correos.",
        "tier": "1.500 gratis al día, sin tarjeta",
        "enlace": "https://aistudio.google.com/apikey",
        "env": "GEMINI_API_KEY",
        "endpoint": "/resumir · /clasificar-cv · /extraer-datos-cv · /preguntas-entrevista · /redactar-correo",
        "validar": "gemini",
    },
]

_VALIDADORES = {
    "hunter": conectores.validar_hunter,
    "pdl": conectores.validar_pdl,
    "gemini": conectores.validar_gemini,
}


@app.post("/recomendar", tags=["meta"])
async def recomendar(payload: dict = Body(...)):
    necesidad = (payload.get("necesidad") or "").lower()
    hits = [c for c in CAPACIDADES if any(p in necesidad for p in c["palabras"])]
    if not hits:
        hits = CAPACIDADES  # si no reconoce la necesidad, muestra todas las opciones
    salida = []
    for c in hits:
        estado = await _VALIDADORES[c["validar"]]()
        salida.append({
            "titulo": c["titulo"], "proveedor": c["proveedor"], "para_que": c["para_que"],
            "tier": c["tier"], "enlace": c["enlace"], "env": c["env"],
            "endpoint": c["endpoint"], "estado": estado,
        })
    return {"recomendaciones": salida}

@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def asistente():
    ruta = BASE / "asistente.html"
    if ruta.exists():
        return HTMLResponse(ruta.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Coloca asistente.html junto a main.py</h1>")


# ---------- Crear API desde el dialogo (proponer -> crear) ----------
def _guardar_y_montar(spec: dict):
    registry["endpoints"] = [e for e in registry["endpoints"] if e.get("ruta") != spec["ruta"]]
    registry["endpoints"].append(spec)
    guardar_registry(registry)
    montar(spec)
    app.openapi_schema = None


@app.post("/crear", tags=["meta"], summary="Crea (monta) una API a partir de una spec ya propuesta")
async def crear(body: dict = Body(...)):
    spec = body.get("spec") or body
    for campo in ("ruta", "prompt_template", "entrada"):
        if campo not in spec:
            raise HTTPException(422, f"A la spec le falta '{campo}'.")
    if not str(spec["ruta"]).startswith("/"):
        spec["ruta"] = "/" + str(spec["ruta"]).strip("/ ")
    spec.setdefault("descripcion", spec["ruta"])
    spec.setdefault("proveedores", ["gemini", "groq"])
    spec.setdefault("privado", False)
    _guardar_y_montar(spec)
    return {"creado": spec, "prueba": f"POST {spec['ruta']} con {{{', '.join(spec.get('entrada', []))}}}"}


@app.post("/crear-o-recomendar", tags=["meta"],
          summary="Diálogo: si es dato te da la llave, si es texto propone crear la API")
async def crear_o_recomendar(body: dict = Body(...)):
    necesidad_txt = body.get("necesidad") or ""
    necesidad = necesidad_txt.lower()

    # 1) Necesidad de DATOS (correo / telefono) -> recomendar proveedor + llave
    data_hits = [c for c in CAPACIDADES
                 if c["id"] in ("correo", "telefono") and any(p in necesidad for p in c["palabras"])]
    if data_hits:
        salida = []
        for c in data_hits:
            estado = await _VALIDADORES[c["validar"]]()
            salida.append({
                "titulo": c["titulo"], "proveedor": c["proveedor"], "para_que": c["para_que"],
                "tier": c["tier"], "enlace": c["enlace"], "env": c["env"],
                "endpoint": c["endpoint"], "estado": estado,
            })
        return {"tipo": "datos", "recomendaciones": salida}

    # 2) Necesidad de TEXTO/RAZONAMIENTO -> crear una API nueva (necesita Gemini)
    estado_g = await conectores.validar_gemini()
    if estado_g.get("valida") is not True:
        return {"tipo": "necesita_llave", "proveedor": "Gemini",
                "para_que": "Crear APIs que razonan sobre texto (resumir, clasificar, extraer, redactar).",
                "tier": "1.500 gratis al día, sin tarjeta",
                "enlace": "https://aistudio.google.com/apikey",
                "env": "GEMINI_API_KEY", "estado": estado_g}

    prompt = META_PROMPT.replace("<<<NECESIDAD>>>", necesidad_txt)
    crudo = await run_task({"proveedores": ["gemini", "groq"], "privado": False}, prompt)
    try:
        spec = json.loads(_extraer_json(crudo))
    except Exception as e:
        raise HTTPException(502, {"error": "No pude armar la propuesta", "detalle": str(e)})
    return {"tipo": "propuesta", "spec": spec}


# ---------- Código de acceso (para compartir con solo tus personas) ----------
from starlette.responses import JSONResponse as _JSONResponse


@app.middleware("http")
async def _control_acceso(request, call_next):
    codigo = os.getenv("ACCESS_CODE", "").strip()
    # Si defines ACCESS_CODE, las acciones (POST) exigen el código.
    if codigo and request.method == "POST":
        if request.headers.get("X-Access-Code", "") != codigo:
            return _JSONResponse({"detail": "Código de acceso requerido o incorrecto."}, status_code=401)
    return await call_next(request)
