#!/bin/bash
# Generador de APIs - configuracion automatica para Mac
cd "$(dirname "$0")" || exit 1

echo "=============================================="
echo "  Generador de APIs - preparando todo"
echo "=============================================="
echo ""

# 1. Revisar Python
if ! command -v python3 >/dev/null 2>&1; then
  echo "No encontre Python 3 en tu Mac."
  echo "Instalalo desde https://www.python.org/downloads/ (boton amarillo grande),"
  echo "abre el instalador, dale Continuar hasta el final, y vuelve a abrir este archivo."
  echo ""
  read -p "Presiona Enter para cerrar."
  exit 1
fi

# 2. Crear el espacio aislado del proyecto
if [ ! -d ".venv" ]; then
  echo "Creando el espacio aislado del proyecto..."
  python3 -m venv .venv
fi
source .venv/bin/activate

# 3. Instalar dependencias
echo "Instalando las piezas necesarias (la primera vez tarda 1-2 min)..."
pip install --quiet --upgrade pip
pip install --quiet -r requirements.txt

# 4. Crear el archivo de llaves si no existe
if [ ! -f ".env" ]; then
  cp .env.example .env
fi

# 5. Verificar que exista al menos la llave de Gemini
if ! grep -qE '^GEMINI_API_KEY=.+' .env; then
  echo ""
  echo "----------------------------------------------"
  echo "  FALTA UN PASO (solo lo puedes hacer tu):"
  echo "  Pega tus llaves gratis en el archivo que voy a abrir."
  echo ""
  echo "  Gemini (obligatoria): https://aistudio.google.com/apikey"
  echo "  Groq   (opcional):    https://console.groq.com/keys"
  echo ""
  echo "  1) Copia tu llave de Gemini"
  echo "  2) Pegala despues de   GEMINI_API_KEY="
  echo "  3) Guarda con Cmd + S y cierra la ventanita"
  echo "  4) Vuelve a abrir (doble clic) este mismo archivo"
  echo "----------------------------------------------"
  sleep 1
  open -e .env
  echo ""
  read -p "Presiona Enter para cerrar."
  exit 0
fi

# 6. Encender el servidor y abrir el navegador
echo ""
echo "Todo listo. Encendiendo el servidor..."
echo "Se abrira solo en tu navegador (http://localhost:8000/docs)."
echo "Para apagarlo cuando termines: Control + C aqui."
echo ""
( sleep 4; open "http://localhost:8000/docs" ) &
uvicorn main:app --reload
