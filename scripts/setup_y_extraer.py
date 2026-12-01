#!/usr/bin/env python3
"""
Extractor autoinstalable de métricas públicas de TikTok para la skill
'La próxima decisión · Asesor quincenal para cuentas de TikTok'.

Características:
  - Aísla dependencias (yt-dlp) en un entorno virtual local (.venv)
    dentro de la carpeta de la skill, sin ensuciar el Python global del sistema.
  - Compatible con Windows, macOS y Linux (incluyendo entornos PEP 668).
  - Guarda histórico por fecha de captura sin duplicados.

Uso:
  python scripts/setup_y_extraer.py b3tterfoods --limite 20
  python scripts/setup_y_extraer.py "https://www.tiktok.com/@usuario/video/123456" --limite 15
  python scripts/setup_y_extraer.py   (modo interactivo)
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import tempfile
from contextlib import contextmanager
from urllib.parse import urlparse
import venv
from datetime import datetime
from pathlib import Path

ENV_REEXEC = "TIKTOK_SKILL_IN_VENV"
PAQUETES_REQUERIDOS = [("yt_dlp", "yt-dlp")]


def ruta_python_venv(venv_dir: Path) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def faltan_paquetes_en_actual() -> list[str]:
    return [pkg for mod, pkg in PAQUETES_REQUERIDOS if importlib.util.find_spec(mod) is None]


def asegurar_entorno_aislado(raiz_skill: Path, permitir_instalacion: bool = True) -> None:
    """
    Si el intérprete actual ya tiene yt_dlp y curl_cffi disponibles, continúa sin tocar nada.
    Si faltan, crea (o reutiliza) un entorno virtual aislado en <raiz_skill>/.venv,
    instala allí las dependencias y relanza el script dentro de ese .venv.
    """
    faltan = faltan_paquetes_en_actual()
    if not faltan:
        return

    venv_dir = raiz_skill / ".venv"
    py_venv = ruta_python_venv(venv_dir)
    ya_en_venv_propio = os.environ.get(ENV_REEXEC) == "1" or (
        Path(sys.executable).resolve() == py_venv.resolve() if py_venv.exists() else False
    )

    if not permitir_instalacion:
        print(
            f"[ERROR] Faltan dependencias ({', '.join(faltan)}). "
            f"Crea un entorno virtual e instálalas con: pip install {' '.join(faltan)}",
            file=sys.stderr,
        )
        sys.exit(1)

    if not ya_en_venv_propio:
        if not py_venv.exists():
            print(f"[INFO] Creando entorno virtual aislado en: {venv_dir}")
            try:
                venv.create(venv_dir, with_pip=True)
            except Exception as exc:
                print(
                    f"[ERROR] No se pudo crear el entorno virtual en {venv_dir}: {exc}\n"
                    "En Linux/Debian puede requerir instalar python3-venv.",
                    file=sys.stderr,
                )
                sys.exit(1)

        # Comprobar qué falta dentro del .venv
        check_cmd = [
            str(py_venv),
            "-c",
            "import importlib.util, sys; "
            "mods = ['yt_dlp']; "
            "miss = [m for m in mods if importlib.util.find_spec(m) is None]; "
            "print(','.join(miss))",
        ]
        chk = subprocess.run(check_cmd, capture_output=True, text=True)
        if chk.returncode != 0:
            sys.exit("El intérprete virtual no pudo comprobar sus dependencias.")
        faltan_en_venv = [m for m in chk.stdout.strip().split(",") if m]

        if faltan_en_venv:
            mapa = dict(PAQUETES_REQUERIDOS)
            paquetes_instalar = [mapa[m] for m in faltan_en_venv if m in mapa]
            print(f"[INFO] Instalando dependencias en .venv aislado: {', '.join(paquetes_instalar)}...")
            res_pip = subprocess.run(
                [str(py_venv), "-m", "pip", "install", "--quiet", *paquetes_instalar],
                capture_output=True,
                text=True,
            )
            if res_pip.returncode != 0:
                print("[ERROR] Falló la instalación en el entorno virtual aislado.", file=sys.stderr)
                print(res_pip.stderr, file=sys.stderr)
                sys.exit(1)
            print("[OK] Dependencias listas en .venv (Python global intacto).")

        # Relanzar el propio script usando el Python del .venv
        env = os.environ.copy()
        env[ENV_REEXEC] = "1"
        res_reexec = subprocess.run([str(py_venv), str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
        sys.exit(res_reexec.returncode)

    # Si ya estábamos dentro del .venv y aún falta algo
    print(f"[INFO] Completando instalación en .venv: {', '.join(faltan)}...")
    res_pip = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--quiet", *faltan],
        capture_output=True,
        text=True,
    )
    if res_pip.returncode != 0:
        print("[ERROR] No se pudieron instalar las dependencias en .venv.", file=sys.stderr)
        print(res_pip.stderr, file=sys.stderr)
        sys.exit(1)
    print("[OK] Dependencias listas.")


def limpiar_nombre(texto: str) -> str:
    limpio = re.sub(r"[^a-zA-Z0-9._-]+", "_", texto.strip().lstrip("@"))
    return limpio or "cuenta_tiktok"


def resolver_entrada(entrada: str, yt_dlp_mod) -> tuple[str, str]:
    """Convierte @usuario, URL de perfil o URL de vídeo en una URL extraíble."""
    entrada = entrada.strip()

    if entrada.startswith("http"):
        destino = urlparse(entrada)
        if destino.scheme != "https" or destino.hostname not in {"www.tiktok.com", "tiktok.com", "vm.tiktok.com", "vt.tiktok.com", "m.tiktok.com"}:
            raise ValueError("Se requiere una dirección HTTPS pública de TikTok.")
    elif not re.fullmatch(r"@?[A-Za-z0-9._]{1,24}", entrada):
        raise ValueError("El usuario de TikTok no es válido.")
    # URL de vídeo concreto -> intenta extraer channel_id para sortear bloqueos de perfil
    if entrada.startswith("http") and ("/video/" in entrada or "/photo/" in entrada or "vm.tiktok.com" in entrada):
        print("[INFO] Detectado enlace de publicación individual; resolviendo identificador del perfil...")
        with yt_dlp_mod.YoutubeDL({"quiet": True, "skip_download": True}) as ydl:
            info = ydl.extract_info(entrada, download=False)
            channel_id = info.get("channel_id")
            usuario = info.get("uploader_id") or info.get("uploader") or "desconocido"
            if channel_id:
                return f"tiktokuser:{channel_id}", limpiar_nombre(usuario)
            return f"https://www.tiktok.com/@{usuario}", limpiar_nombre(usuario)

    # URL de perfil completo
    if entrada.startswith("http"):
        m = re.search(r"tiktok\.com/@([^/?#]+)", entrada)
        usuario = m.group(1) if m else "cuenta_tiktok"
        return entrada, limpiar_nombre(usuario)

    # Usuario simple con o sin @
    usuario = entrada.lstrip("@").strip()
    return f"https://www.tiktok.com/@{usuario}", limpiar_nombre(usuario)


def extraer_perfil(entrada: str, limite: int = 20) -> tuple[str, list[dict]]:
    import yt_dlp  # noqa: PLC0415

    url, nombre_cuenta = resolver_entrada(entrada, yt_dlp)
    fecha_captura = datetime.now().astimezone().isoformat(timespec="microseconds")

    opciones = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": False,
        "playlistend": limite,
        "ignoreerrors": True,
    }

    resultados: list[dict] = []
    try:
        with yt_dlp.YoutubeDL(opciones) as ydl:
            info = ydl.extract_info(url, download=False)
            if info and "entries" in info:
                info = {**info, "entries": list(info["entries"])}
    except Exception as exc:
        msg = str(exc)
        if "secondary user ID" in msg or "embedding disabled" in msg:
            print(
                "[SECONDARY_USER_ID] Este perfil restringe la lectura directa por @usuario. "
                "Vuelve a ejecutar el script pegando el enlace completo de UN vídeo de esa cuenta.",
                file=sys.stderr,
            )
            return nombre_cuenta, []
        print(f"[ERROR] Fallo al consultar {entrada}: {msg}", file=sys.stderr)
        return nombre_cuenta, []

    if not info or "entries" not in info:
        print(
            f"[AVISO] No se obtuvieron vídeos de '{entrada}'. "
            "Comprueba que el @usuario existe, es público y tiene vídeos, o prueba pegando el enlace de 1 vídeo suyo.",
            file=sys.stderr,
        )
        return nombre_cuenta, []

    for v in info["entries"]:
        if not v:
            continue
        ts = v.get("timestamp")
        fecha_pub = datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else str(v.get("upload_date") or "")
        if len(fecha_pub) == 8 and fecha_pub.isdigit():
            fecha_pub = f"{fecha_pub[:4]}-{fecha_pub[4:6]}-{fecha_pub[6:8]}"

        resultados.append({
            "cuenta": v.get("uploader_id") or nombre_cuenta,
            "fecha_captura": fecha_captura,
            "id": str(v.get("id") or ""),
            "fecha": fecha_pub,
            "duracion_seg": v.get("duration"),
            "vistas": v.get("view_count"),
            "likes": v.get("like_count"),
            "comentarios": v.get("comment_count"),
            "compartidos": v.get("repost_count"),
            "descripcion": (v.get("description") or "").replace("\n", " ").strip(),
            "url": v.get("webpage_url") or "",
        })

    return nombre_cuenta, resultados


@contextmanager
def guardar_atomico(ruta, encoding):
    with tempfile.NamedTemporaryFile(mode="w", dir=ruta.parent, encoding=encoding,
                                     newline="", delete=False) as salida:
        temporal = Path(salida.name)
    try:
        with temporal.open("w", encoding=encoding, newline="") as f:
            yield f
        temporal.replace(ruta)
    finally:
        temporal.unlink(missing_ok=True)


def actualizar_historico(ruta_historico: Path, nuevas_filas: list[dict]) -> int:
    """Guarda cada captura con su fecha real sin duplicar (cuenta, id, fecha_captura)."""
    por_clave = {}


    if ruta_historico.exists():
        with open(ruta_historico, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                clave = (row.get("cuenta", ""), row.get("id", ""), row.get("fecha_captura", ""))
                por_clave[clave] = row

    agregadas = 0
    for row in nuevas_filas:
        clave = (str(row["cuenta"]), str(row["id"]), str(row["fecha_captura"]))
        if clave not in por_clave:
            agregadas += 1
        por_clave[clave] = row

    if por_clave:
        campos = list(dict.fromkeys(k for row in por_clave.values() for k in row))
        with guardar_atomico(ruta_historico, "utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=campos)
            writer.writeheader()
            writer.writerows(por_clave.values())
    return agregadas


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extrae métricas públicas de TikTok listas para la skill de asesoría quincenal."
    )
    parser.add_argument(
        "entradas",
        nargs="*",
        help="Uno o varios @usuarios de TikTok o URLs de un vídeo suyo.",
    )
    parser.add_argument("--limite", type=int, default=20, help="Número máximo de vídeos por cuenta (defecto: 20).")
    parser.add_argument("--salida", type=str, default=None, help="Carpeta donde guardar los archivos.")
    parser.add_argument("--no-install", action="store_true", help="No instalar dependencias automáticamente.")
    parser.add_argument("--informe", action="store_true", help="Calcular y guardar el informe para esta extracción")
    args = parser.parse_args()

    if args.limite < 1:
        parser.error("--limite debe ser positivo")
    raiz_skill = Path(__file__).resolve().parent.parent
    asegurar_entorno_aislado(raiz_skill, permitir_instalacion=not args.no_install)

    entradas = args.entradas
    if not entradas:
        print("=== Extractor rápido de TikTok · La próxima decisión ===")
        texto = input("Escribe tu @usuario de TikTok (o pega el link de un vídeo): ").strip()
        if not texto:
            print("No se introdujo ninguna cuenta. Saliendo.")
            sys.exit(0)
        entradas = [x.strip() for x in texto.split(",") if x.strip()]

    carpeta_salida = Path(args.salida) if args.salida else (raiz_skill / "datos")
    carpeta_salida.mkdir(parents=True, exist_ok=True)

    hoy = datetime.now().strftime("%Y-%m-%d")
    todas_las_filas: list[dict] = []
    nombres_cuentas: list[str] = []

    for i, entrada in enumerate(entradas):
        print(f"[INFO] Extrayendo últimos {args.limite} vídeos de: {entrada}...")
        try:
            nombre, filas = extraer_perfil(entrada, limite=args.limite)
        except Exception as exc:
            print(f"[ERROR] No se pudo resolver el perfil: {exc}", file=sys.stderr)
            filas = []
        if filas:
            nombres_cuentas.append(nombre)
            todas_las_filas.extend(filas)
            print(f"[OK] {len(filas)} vídeos extraídos de @{nombre}.")
        if i < len(entradas) - 1:
            time.sleep(2)

    if not todas_las_filas:
        print("[ERROR] No se guardaron datos. Revisa los avisos anteriores.", file=sys.stderr)
        sys.exit(2)

    prefijo = nombres_cuentas[0] if len(set(nombres_cuentas)) == 1 else "varias_cuentas"
    ruta_csv = carpeta_salida / f"{prefijo}_{hoy}.csv"
    ruta_json = carpeta_salida / f"{prefijo}_{hoy}.json"
    ruta_hist = carpeta_salida / f"historico_{prefijo}.csv"

    with guardar_atomico(ruta_json, "utf-8") as f:
        json.dump(todas_las_filas, f, ensure_ascii=False, indent=2)

    with guardar_atomico(ruta_csv, "utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(todas_las_filas[0].keys()))
        writer.writeheader()
        writer.writerows(todas_las_filas)

    nuevas_hist = actualizar_historico(ruta_hist, todas_las_filas)

    print("\n=== EXTRACCIÓN COMPLETADA ===")
    print(f"CSV listo para analizar : {ruta_csv}")
    print(f"JSON listo para analizar: {ruta_json}")
    print(f"Histórico actualizado   : {ruta_hist} (+{nuevas_hist} registros nuevos)")
    if args.informe:
        subprocess.run([sys.executable, str(raiz_skill / "scripts/calcular_metricas.py"), str(ruta_hist),
                        "--guardar", str(carpeta_salida / "resumen_metricas.md")], check=True)


if __name__ == "__main__":
    main()
