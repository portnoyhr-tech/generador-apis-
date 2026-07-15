"""Conectores a proveedores de DATOS reales (no IA).
Aqui el valor viene de la base de datos del proveedor, no de un modelo.
Proveedor inicial: Hunter.io (plan gratis: 50 busquedas/mes, con API)."""

import os
import httpx

HUNTER_BASE = "https://api.hunter.io/v2"


class ConectorError(Exception):
    pass


def _hunter_key() -> str:
    k = os.getenv("HUNTER_API_KEY", "").strip()
    if not k:
        raise ConectorError(
            "Falta HUNTER_API_KEY en tu archivo .env. "
            "Consiguela gratis (50/mes) en https://hunter.io/api-keys"
        )
    return k


async def hunter_buscar_email(nombre: str, empresa: str) -> dict:
    """Encuentra el correo de trabajo de una persona a partir de nombre + empresa."""
    params = {"full_name": nombre, "api_key": _hunter_key()}
    # Si 'empresa' parece un dominio (ej. acme.com) lo usamos como dominio;
    # si es un nombre (ej. Acme Corp), Hunter lo resuelve solo.
    if "." in empresa and " " not in empresa:
        params["domain"] = empresa
    else:
        params["company"] = empresa

    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.get(f"{HUNTER_BASE}/email-finder", params=params)

    if r.status_code == 401:
        raise ConectorError("Tu llave de Hunter no es valida.")
    if r.status_code == 429:
        raise ConectorError("Se acabaron tus creditos gratis de Hunter este mes (50/mes).")
    r.raise_for_status()

    d = r.json().get("data", {})
    verif = d.get("verification") or {}
    return {
        "nombre": nombre,
        "empresa": empresa,
        "email": d.get("email"),
        "confianza": d.get("score"),          # 0-100
        "cargo": d.get("position"),
        "dominio": d.get("domain"),
        "verificacion": verif.get("status"),  # valid / accept_all / unknown ...
    }


async def hunter_enriquecer_lista(contactos: list) -> dict:
    """Aplica la busqueda de correo a una lista de {nombre, empresa}."""
    resultados = []
    for item in contactos:
        nombre = (item or {}).get("nombre", "")
        empresa = (item or {}).get("empresa", "")
        try:
            resultados.append(await hunter_buscar_email(nombre, empresa))
        except ConectorError as e:
            resultados.append({"nombre": nombre, "empresa": empresa, "error": str(e)})
            # si se acabaron los creditos, dejamos de gastar intentos
            if "creditos" in str(e):
                break
    return {"total": len(resultados), "resultados": resultados}


# ---------- People Data Labs (perfil + telefono) ----------
PDL_BASE = "https://api.peopledatalabs.com/v5"


def _pdl_key() -> str:
    k = os.getenv("PDL_API_KEY", "").strip()
    if not k:
        raise ConectorError(
            "Falta PDL_API_KEY en tu archivo .env. "
            "Consiguela gratis (100/mes) en https://dashboard.peopledatalabs.com"
        )
    return k


async def pdl_enriquecer(nombre: str, empresa: str, pais: str = "") -> dict:
    """Enriquece: telefono, cargo, LinkedIn, ubicacion, correos (cuando PDL los tiene)."""
    headers = {"X-Api-Key": _pdl_key()}
    params = {"name": nombre, "company": empresa, "min_likelihood": 4}
    if pais:
        params["country"] = pais

    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.get(f"{PDL_BASE}/person/enrich", headers=headers, params=params)

    if r.status_code == 404:
        return {"encontrado": False}
    if r.status_code == 401:
        raise ConectorError("Tu llave de PDL no es valida.")
    if r.status_code in (402, 429):
        raise ConectorError("Se acabaron tus creditos gratis de PDL este mes (100/mes).")
    r.raise_for_status()

    j = r.json()
    d = j.get("data", {}) or {}
    telefonos = d.get("phone_numbers") or []
    if d.get("mobile_phone") and d["mobile_phone"] not in telefonos:
        telefonos = [d["mobile_phone"]] + telefonos
    correos = [e.get("address") for e in (d.get("emails") or []) if e.get("address")]
    return {
        "encontrado": True,
        "likelihood": j.get("likelihood"),      # 1-10, confianza del match
        "cargo": d.get("job_title"),
        "empresa_actual": d.get("job_company_name"),
        "linkedin": d.get("linkedin_url"),
        "ubicacion": d.get("location_name"),
        "telefonos": telefonos,
        "correos": correos,
    }


# ---------- Verificacion de llaves (diagnostico) ----------
async def validar_gemini() -> dict:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return {"configurada": False, "detalle": "No has puesto GEMINI_API_KEY en el .env."}
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={key}")
        if r.status_code == 200:
            return {"configurada": True, "valida": True}
        if r.status_code in (400, 401, 403):
            return {"configurada": True, "valida": False,
                    "detalle": "Google rechazo la llave. Sacala de aistudio.google.com/apikey, sin comillas ni espacios."}
        return {"configurada": True, "valida": False, "detalle": f"Respuesta inesperada ({r.status_code})."}
    except Exception as e:
        return {"configurada": True, "valida": None, "detalle": f"No se pudo verificar: {e}"}


async def validar_hunter() -> dict:
    key = os.getenv("HUNTER_API_KEY", "").strip()
    if not key:
        return {"configurada": False, "detalle": "No has puesto HUNTER_API_KEY en el .env."}
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.get(f"{HUNTER_BASE}/account", params={"api_key": key})
        if r.status_code == 200:
            return {"configurada": True, "valida": True}
        if r.status_code == 401:
            return {"configurada": True, "valida": False,
                    "detalle": "Hunter rechazo la llave. Debe ser de hunter.io/api-keys (NO de Apollo u otro), sin espacios."}
        return {"configurada": True, "valida": False, "detalle": f"Respuesta inesperada de Hunter ({r.status_code})."}
    except Exception as e:
        return {"configurada": True, "valida": None, "detalle": f"No se pudo verificar: {e}"}


async def validar_pdl() -> dict:
    key = os.getenv("PDL_API_KEY", "").strip()
    if not key:
        return {"configurada": False, "detalle": "No has puesto PDL_API_KEY en el .env (opcional, solo para telefono/perfil)."}
    try:
        # sin parametros: si la llave es valida devuelve 400 (faltan datos); si es mala, 401. No gasta credito.
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.get(f"{PDL_BASE}/person/enrich", headers={"X-Api-Key": key})
        if r.status_code == 401:
            return {"configurada": True, "valida": False,
                    "detalle": "PDL rechazo la llave. Debe ser de peopledatalabs.com, sin espacios."}
        return {"configurada": True, "valida": True}
    except Exception as e:
        return {"configurada": True, "valida": None, "detalle": f"No se pudo verificar: {e}"}
