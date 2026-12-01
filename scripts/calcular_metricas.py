#!/usr/bin/env python3
"""
Motor de cálculo determinista para la skill 'La próxima decisión'.
Sin dependencias externas (solo librería estándar de Python).

Admite:
  - CSV / JSON generados por setup_y_extraer.py
  - CSV oficiales exportados desde TikTok Studio (español o inglés)

Uso:
  python scripts/calcular_metricas.py datos/b3tterfoods_2026-12-01.csv
  python scripts/calcular_metricas.py datos/tiktok_videos.csv --cuenta paugarciamila
  python scripts/calcular_metricas.py datos/export_studio.csv --fecha-corte 2026-12-01 --json
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# Mapeo flexible de columnas (scraper propio + TikTok Studio ES/EN)
MAPEO_COLUMNAS = {
    "clics": ["clics", "clicks"], "conversiones": ["conversiones", "conversions"],
    "nivel": ["attribution_level", "nivel_atribucion"], "recurso": ["resource_id", "recurso", "alojamiento_id"],
    "horas": ["horas", "production_hours"], "formato": ["formato", "content_type"],
    "cuenta": ["cuenta", "account", "uploader", "usuario", "author"],
    "id": ["id", "video_id", "video id", "id del vídeo", "id de vídeo"],
    "fecha": [
        "fecha", "date", "post time", "create time", "publish date",
        "fecha de publicación", "hora de publicación", "upload_date",
    ],
    "fecha_captura": ["fecha_captura", "capture_date", "captured_at"],
    "duracion_seg": [
        "duracion_seg", "duration", "duración", "duración (s)", "video duration", "duración del vídeo",
    ],
    "vistas": [
        "vistas", "views", "view_count", "total views", "visualizaciones",
        "reproducciones", "reproducciones de vídeo", "video views",
    ],
    "likes": ["likes", "like_count", "total likes", "me gusta", "total me gusta"],
    "comentarios": ["comentarios", "comments", "comment_count", "total comments", "total comentarios"],
    "compartidos": [
        "compartidos", "shares", "repost_count", "share_count", "total shares", "veces compartido",
    ],
    "guardados": ["guardados", "saves", "collect_count", "favorites", "favoritos"],
    "retencion_completa_pct": [
        "watched full video", "vieron el vídeo completo", "porcentaje vídeo completo", "full_video_pct",
    ],
    "tiempo_medio_seg": [
        "average watch time", "tiempo medio de visualización", "avg_watch_time",
    ],
    "descripcion": [
        "descripcion", "descripción", "description", "video title", "title", "título", "título del vídeo",
    ],
    "url": ["url", "link", "webpage_url", "video link", "enlace", "enlace del vídeo"],
}

PATRON_PUBLI = re.compile(r"(?:\bpubli\b|\bpublicidad\b|\bad\b|#ad\b|colaboraci[oó]n con|patrocinado)", re.I)
PATRON_SORTEO = re.compile(r"(?:\bsorteo\b|\bgiveaway\b|\bganador[a]?\b)", re.I)


def normalizar_clave(nombre: str) -> str:
    return re.sub(r"\s+", " ", nombre.strip().lower().replace("\ufeff", ""))


def parsear_numero(valor: Any, contador: bool = False) -> float | None:
    if valor is None or isinstance(valor, bool):
        return None
    s = str(valor).strip().lower().removesuffix("%").removesuffix("s").strip()
    factor = 1
    if s.endswith(("k", "m")):
        factor = 1000 if s.endswith("k") else 1000000
        s = s[:-1]
    s = re.sub(r"(?<=\d)[\s\u202f]+(?=\d{3}(?:\D|$))", "", s)
    if contador and factor == 1 and isinstance(valor, str) and re.fullmatch(r"[1-9]\d{0,2}([.,])\d{3}(?:\1\d{3})*", s):
        s = s.replace(".", "").replace(",", "")
    elif "," in s and "." in s:
        miles = "." if s.rfind(",") > s.rfind(".") else ","
        s = s.replace(miles, "")
    try:
        n = float(s.replace(",", ".")) * factor
    except ValueError:
        return None
    if not math.isfinite(n) or n < 0 or (contador and not n.is_integer()):
        return None
    return n


def parsear_duracion(valor: Any) -> float | None:
    if valor is None:
        return None
    s = str(valor).strip()
    if ":" in s:
        partes = s.split(":")
        try:
            nums = [float(p) for p in partes]
            if len(nums) == 2:
                return nums[0] * 60 + nums[1] if all(math.isfinite(x) and x >= 0 for x in nums) else None
            if len(nums) == 3:
                return nums[0] * 3600 + nums[1] * 60 + nums[2]
        except ValueError:
            return None
    return parsear_numero(valor)


def parsear_fecha(valor: Any) -> datetime | None:
    if not valor:
        return None
    s = str(valor).strip()
    formatos = [
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%Y%m%d",
        "%B %d, %Y",
        "%b %d, %Y",
        "%d %b %Y",
    ]
    try:
        exacta = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return exacta.astimezone(timezone.utc).replace(tzinfo=None) if exacta.tzinfo else exacta
    except ValueError:
        pass
    # Intentar primero los primeros 10 caracteres si es ISO con zona horaria
    if len(s) == 10 and re.match(r"^\d{4}-\d{2}-\d{2}", s):
        try:
            return datetime.strptime(s[:10], "%Y-%m-%d")
        except ValueError:
            pass
    for fmt in formatos:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def cargar_registros(ruta: Path) -> list[dict]:
    ext = ruta.suffix.lower()
    if ext == ".json":
        with open(ruta, "r", encoding="utf-8-sig") as f:
            bruto = json.load(f)
        if isinstance(bruto, dict):
            bruto = bruto.get("entries") or bruto.get("videos") or [bruto]
    elif ext == ".csv":
        with open(ruta, "r", encoding="utf-8-sig", newline="") as f:
            muestra = f.read(4096)
            f.seek(0)
            try:
                dialecto = csv.Sniffer().sniff(muestra, delimiters=",;\t")
            except csv.Error:
                dialecto = csv.excel
            bruto = list(csv.DictReader(f, dialect=dialecto))
    else:
        raise ValueError(f"Formato no soportado: {ext}. Usa .csv o .json.")

    normalizados: list[dict] = []
    nombre_defecto = re.sub(r"_\d{4}-\d{2}-\d{2}$", "", ruta.stem.removeprefix("historico_"))

    for fila in bruto:
        if not isinstance(fila, dict):
            continue
        mapa_fila = {normalizar_clave(k): v for k, v in fila.items() if k is not None}

        def obtener(campo: str) -> Any:
            for alias in MAPEO_COLUMNAS[campo]:
                if alias in mapa_fila and str(mapa_fila[alias]).strip() != "":
                    return mapa_fila[alias]
            return None

        nivel = str(obtener("nivel") or "").strip().casefold()
        if nivel and nivel not in {"post", "publicacion", "publicación", "video", "vídeo"}:
            continue
        if obtener("recurso") and not (obtener("id") or obtener("url")):
            continue
        vistas = parsear_numero(obtener("vistas"), contador=True)
        if vistas is None:
            # Distinguimos cero/ausente: si no hay vistas válidas positivas no calculamos tasas x1k
            continue

        fecha_dt = parsear_fecha(obtener("fecha"))
        fecha_cap_dt = parsear_fecha(obtener("fecha_captura"))
        likes = parsear_numero(obtener("likes"), contador=True)
        comentarios = parsear_numero(obtener("comentarios"), contador=True)
        compartidos = parsear_numero(obtener("compartidos"), contador=True)
        guardados = parsear_numero(obtener("guardados"), contador=True)
        duracion = parsear_duracion(obtener("duracion_seg"))
        retencion = parsear_numero(obtener("retencion_completa_pct"))
        tiempo_medio = parsear_duracion(obtener("tiempo_medio_seg"))
        desc = str(obtener("descripcion") or "").strip()

        if fecha_dt and fecha_cap_dt and fecha_cap_dt.date() < fecha_dt.date():
            continue
        normalizados.append({
            "cuenta": str(obtener("cuenta") or nombre_defecto).strip().lstrip("@"),
            "id": str(obtener("id") or obtener("url") or ""),
            "fecha_dt": fecha_dt,
            "fecha": fecha_dt.strftime("%Y-%m-%d") if fecha_dt else "",
            "fecha_captura_dt": fecha_cap_dt,
            "duracion_seg": duracion,
            "vistas": int(round(vistas)),
            "likes": int(likes) if likes is not None else None,
            "comentarios": int(comentarios) if comentarios is not None else None,
            "compartidos": int(compartidos) if compartidos is not None else None,
            "guardados": int(round(guardados)) if guardados is not None else None,
            "retencion_completa_pct": retencion,
            "tiempo_medio_seg": tiempo_medio,
            "likes_x1k": (likes / vistas) * 1000.0 if vistas and likes is not None else None,
            "com_x1k": (comentarios / vistas) * 1000.0 if vistas and comentarios is not None else None,
            "comp_x1k": (compartidos / vistas) * 1000.0 if vistas and compartidos is not None else None,
            "es_publi": bool(PATRON_PUBLI.search(desc)),
            "es_sorteo": bool(PATRON_SORTEO.search(desc)),
            "descripcion": desc,
            "clics": parsear_numero(obtener("clics"), contador=True),
            "conversiones": parsear_numero(obtener("conversiones"), contador=True),
            "horas": parsear_numero(obtener("horas")),
            "formato": str(obtener("formato") or "sin especificar").casefold(),
            "url": str(obtener("url") or ""),
        })

    return normalizados


def mediana_segura(valores: list[float]) -> float | None:
    return statistics.median(valores) if valores else None


def rendimiento_por_hora(items, campo):
    medidos = [r for r in items if r[campo] is not None and r["horas"] and r["horas"] > 0]
    return round(sum(r[campo] for r in medidos) / sum(r["horas"] for r in medidos), 2) if medidos else None


def analizar_cuenta(cuenta: str, filas: list[dict], fecha_corte: datetime) -> dict:
    # Si hay capturas repetidas del mismo id en un histórico, quedarse con la captura más reciente para el estado actual
    por_id: dict[str, dict] = {}
    sin_id: list[dict] = []
    for r in filas:
        if r["fecha_captura_dt"] and r["fecha_captura_dt"].date() > fecha_corte.date():
            continue
        if r["fecha_dt"] and r["fecha_dt"].date() > fecha_corte.date():
            continue
        if r["id"]:
            prev = por_id.get(r["id"])
            if prev is None:
                por_id[r["id"]] = r
            else:
                f_prev = prev["fecha_captura_dt"] or datetime.min
                f_act = r["fecha_captura_dt"] or datetime.min
                if f_act >= f_prev:
                    por_id[r["id"]] = r
        else:
            sin_id.append(r)

    items = list(por_id.values()) + sin_id

    if not items:
        raise ValueError(f"@{cuenta}: sin observaciones válidas en el corte.")
    for r in items:
        r["edad_dias"] = (r["fecha_captura_dt"].date() - r["fecha_dt"].date()).days if r["fecha_dt"] and r["fecha_captura_dt"] else None

    fechas_validas = sorted([r["fecha_dt"] for r in items if r["fecha_dt"]])
    span_dias = (fechas_validas[-1] - fechas_validas[0]).days if len(fechas_validas) >= 2 else 0
    dias_inactividad = (fecha_corte - fechas_validas[-1]).days if fechas_validas else None
    vids_por_semana = round((len(fechas_validas) - 1) / (span_dias / 7.0), 2) if span_dias > 0 else None

    vistas_all = [r["vistas"] for r in items]
    med_vistas = mediana_segura(vistas_all) or 0.0
    media_vistas = statistics.mean(vistas_all)
    max_vistas = max(vistas_all)
    min_vistas = min(vistas_all)
    ratio_max_med = round(max_vistas / med_vistas, 1) if med_vistas > 0 else 0.0

    # Filtrado de orgánicos no sorteo para referencia limpia
    limpios = [r for r in items if not r["es_publi"] and not r["es_sorteo"]]
    def med_tasa(grupo, campo):
        valores = [r[campo] for r in grupo if r[campo] is not None]
        return round(statistics.median(valores), 3) if valores else None

    med_likes_1k = med_tasa(limpios, "likes_x1k")
    med_com_1k = med_tasa(limpios, "com_x1k")
    med_comp_1k = med_tasa(limpios, "comp_x1k")
    durs = [r["duracion_seg"] for r in items if r["duracion_seg"] is not None]
    med_dur = round(mediana_segura(durs) or 0.0, 1) if durs else None

    maduros = [r for r in items if r["edad_dias"] is not None and r["edad_dias"] >= 7]
    recientes = [r for r in items if r["edad_dias"] is not None and r["edad_dias"] < 7]

    # Joyas ocultas: vistas < mediana, pero com_x1k >= 2x mediana O comp_x1k >= 2x mediana (excluyendo sorteos)
    joyas = []
    # Comparar capturas de la misma ventana, aun si luego hubo otra captura.
    ventanas = {}
    for r in filas:
        cap, pub = r["fecha_captura_dt"], r["fecha_dt"]
        if not cap or not pub or cap.date() > fecha_corte.date() or not r["id"]:
            continue
        edad = (cap.date() - pub.date()).days
        ventana = 7 if 7 <= edad <= 8 else 30 if 28 <= edad <= 32 else None
        if not ventana or r["es_publi"] or r["es_sorteo"] or r["vistas"] < 100:
            continue
        grupo = ventanas.setdefault((ventana, r["formato"]), {})
        distancia = abs(edad - ventana)
        anterior = grupo.get(r["id"])
        if anterior is None or (distancia, -cap.toordinal()) <= anterior[0]:
            grupo[r["id"]] = ((distancia, -cap.toordinal()), r)
    for (ventana, formato), mediciones in ventanas.items():
        grupo = [par[1] for par in mediciones.values()]
        if len(grupo) < 4:
            continue
        med = statistics.median(r["vistas"] for r in grupo)
        for r in grupo:
            if r["vistas"] >= med:
                continue
            ratios = {}
            for campo in ("com_x1k", "comp_x1k"):
                disponibles = [p[campo] for p in grupo if p[campo] is not None]
                referencia = statistics.median(disponibles) if len(disponibles) >= 4 else None
                ratios[campo] = r[campo] / referencia if referencia and r[campo] is not None else None
            if any(v is not None and v >= 2 for v in ratios.values()):
                joyas.append({**{k:r[k] for k in ("id","fecha","vistas","com_x1k","comp_x1k","descripcion","url")},
                              "ventana_dias":ventana,"formato":formato,"n_comparables":len(grupo),
                              "ratio_com":ratios["com_x1k"],"ratio_comp":ratios["comp_x1k"]})
    pool_dur = [r for r in maduros if 7 <= r["edad_dias"] <= 8]
    tramos = {"<= 45s": [], "46-75s": [], "> 75s": []}
    for r in pool_dur:
        d = r["duracion_seg"]
        if d is None or r["es_publi"] or r["es_sorteo"]:
            continue
        if d <= 45:
            tramos["<= 45s"].append(r)
        elif d <= 75:
            tramos["46-75s"].append(r)
        else:
            tramos["> 75s"].append(r)

    resumen_duracion = {}
    for tramo, grupo in tramos.items():
        if grupo:
            resumen_duracion[tramo] = {
                "n": len(grupo),
                "mediana_vistas": int(round(mediana_segura([x["vistas"] for x in grupo]) or 0)),
                "med_com_1k": med_tasa(grupo, "com_x1k"),
                "med_comp_1k": med_tasa(grupo, "comp_x1k"),
            }

    # Alertas metodológicas automáticas
    alertas = []
    if any(r["fecha_captura_dt"] is None for r in items):
        alertas.append("Hay observaciones sin fecha de captura. Su edad y su posición histórica no están verificadas.")
    if dias_inactividad is not None and dias_inactividad >= 30:
        alertas.append(
            f"Cuenta inactiva ({dias_inactividad} días desde el último vídeo): recomendar pausa o cadencia mensual."
        )
    elif vids_por_semana is not None and vids_por_semana < 1.0:
        alertas.append(
            f"Baja frecuencia ({vids_por_semana} vídeos/semana): considerar entrega mensual para acumular muestra."
        )
    if len(items) > 0 and len(recientes) > len(items) / 2:
        alertas.append(
            f"{len(recientes)}/{len(items)} vídeos tienen menos de 7 días: tratar patrones como indicios tempranos."
        )
    if ratio_max_med >= 5.0:
        alertas.append(
            f"Fuerte sesgo de outlier (Máx/Mediana = {ratio_max_med}x): usar mediana ({int(med_vistas):,}) y nunca la media ({int(media_vistas):,})."
        )
    n_publi = sum(1 for r in items if r["es_publi"])
    n_sorteo = sum(1 for r in items if r["es_sorteo"])
    if n_publi:
        alertas.append(f"Detectadas {n_publi} piezas con señal de publicidad/colaboración (aisladas de la referencia orgánica).")
    if n_sorteo:
        alertas.append(f"Detectadas {n_sorteo} piezas de sorteo (aisladas para no inflar comentarios/1k).")

    # Métricas privadas si provienen de TikTok Studio
    retenciones = [r["retencion_completa_pct"] for r in items if r["retencion_completa_pct"] is not None]
    tiempos_medios = [r["tiempo_medio_seg"] for r in items if r["tiempo_medio_seg"] is not None]
    guardados_x1k = [(r["guardados"] / r["vistas"]) * 1000.0 for r in items if r["guardados"] is not None and r["vistas"] > 0]

    top3 = sorted(items, key=lambda x: x["vistas"], reverse=True)[:3]
    bottom3 = sorted(items, key=lambda x: x["vistas"])[:3]

    return {
        "cuenta": cuenta,
        "fecha_corte": fecha_corte.strftime("%Y-%m-%d"),
        "n_videos": len(items),
        "periodo": f"{fechas_validas[0].strftime('%Y-%m-%d')} a {fechas_validas[-1].strftime('%Y-%m-%d')}" if fechas_validas else "Desconocido",
        "vids_por_semana": vids_por_semana,
        "dias_desde_ultimo": dias_inactividad,
        "maduros_7d": len(maduros),
        "edad_desconocida": sum(r["edad_dias"] is None for r in items),
        "comercial": {k: {"total_atribuido": sum(r[k] for r in items if r[k] is not None) if any(r[k] is not None for r in items) else None,
                            "piezas_con_dato": sum(r[k] is not None for r in items),
                            "por_hora": rendimiento_por_hora(items,k)} for k in ("clics","conversiones")},
        "recientes_menor_7d": len(recientes),
        "mediana_vistas": med_vistas,
        "media_vistas": round(media_vistas, 2),
        "min_vistas": min_vistas,
        "max_vistas": max_vistas,
        "ratio_max_med": ratio_max_med,
        "mediana_duracion_seg": med_dur,
        "mediana_likes_x1k": med_likes_1k,
        "mediana_com_x1k": med_com_1k,
        "mediana_comp_x1k": med_comp_1k,
        "mediana_retencion_completa_pct": round(mediana_segura(retenciones), 2) if retenciones else None,
        "mediana_tiempo_medio_seg": round(mediana_segura(tiempos_medios), 1) if tiempos_medios else None,
        "mediana_guardados_x1k": round(mediana_segura(guardados_x1k), 2) if guardados_x1k else None,
        "tramos_duracion": resumen_duracion,
        "joyas_ocultas": joyas[:5],
        "alertas_metodologicas": alertas,
        "top3_vistas": [
            {"fecha": r["fecha"], "vistas": r["vistas"], "dur": r["duracion_seg"], "com_x1k": r["com_x1k"], "comp_x1k": r["comp_x1k"], "desc": r["descripcion"][:90]}
            for r in top3
        ],
        "bottom3_vistas": [
            {"fecha": r["fecha"], "vistas": r["vistas"], "dur": r["duracion_seg"], "com_x1k": r["com_x1k"], "comp_x1k": r["comp_x1k"], "desc": r["descripcion"][:90]}
            for r in bottom3
        ],
    }


def formatear_markdown(resultados: list[dict]) -> str:
    lineas = ["# Informe Determinista Base · La próxima decisión", ""]
    for r in resultados:
        lineas.append(f"## @{r['cuenta']}")
        lineas.append(
            f"- **Periodo:** {r['periodo']} (`n = {r['n_videos']}` | Maduros >=7d: `{r['maduros_7d']}` | Recientes <7d: `{r['recientes_menor_7d']}` | Corte: `{r['fecha_corte']}`)"
        )
        lineas.append(
            f"- **Ritmo:** `{r['vids_por_semana']}` vídeos/semana | **Días desde último vídeo:** `{r['dias_desde_ultimo']}`"
        )
        lineas.append(
            f"- **Alcance:** Mediana `{r['mediana_vistas']:,}` | Media `{r['media_vistas']:,}` | Rango `{r['min_vistas']:,}`–`{r['max_vistas']:,}` | Ratio Máx/Med `{r['ratio_max_med']}x`"
        )
        lineas.append(
            f"- **Respuesta orgánica (mediana / 1k vistas):** Likes `{r['mediana_likes_x1k']}` | Comentarios `{r['mediana_com_x1k']}` | Compartidos `{r['mediana_comp_x1k']}` | Duración med. `{r['mediana_duracion_seg']}s`"
        )
        if r["mediana_retencion_completa_pct"] is not None or r["mediana_tiempo_medio_seg"] is not None:
            lineas.append(
                f"- **Métricas TikTok Studio:** Vídeo completo med. `{r['mediana_retencion_completa_pct']}%` | Tiempo medio `{r['mediana_tiempo_medio_seg']}s` | Guardados/1k `{r['mediana_guardados_x1k']}`"
            )

        if r["alertas_metodologicas"]:
            lineas.append("\n**Alertas metodológicas:**")
            for a in r["alertas_metodologicas"]:
                lineas.append(f"- {a}")

        if r["tramos_duracion"]:
            lineas.append("\n**Rendimiento por duración (orgánico):**")
            lineas.append("| Tramo | n | Mediana vistas | Com./1k | Comp./1k |")
            lineas.append("| --- | --- | --- | --- | --- |")
            for tramo, vals in r["tramos_duracion"].items():
                lineas.append(
                    f"| {tramo} | {vals['n']} | {vals['mediana_vistas']:,} | {vals['med_com_1k']} | {vals['med_comp_1k']} |"
                )

        if r["joyas_ocultas"]:
            lineas.append("\n**Posibles joyas ocultas (bajo alcance, respuesta >= 2x mediana):**")
            for j in r["joyas_ocultas"]:
                lineas.append(
                    f"- `{j['fecha']}` ({j['vistas']:,} vistas): Com/1k `{j['com_x1k']}` ({j['ratio_com']}x) | Comp/1k `{j['comp_x1k']}` ({j['ratio_comp']}x) — *{j['descripcion']}*"
                )

        lineas.append("\n**Top 3 por vistas:**")
        for t in r["top3_vistas"]:
            lineas.append(
                f"- `{t['fecha']}` · `{t['vistas']:,}` vistas ({t['dur']}s, com/1k `{t['com_x1k']}`, comp/1k `{t['comp_x1k']}`): {t['desc']}"
            )
        lineas.append("\n---\n")

    return "\n".join(lineas).replace("`None", "`Sin dato").replace("(None", "(Sin dato")


def main() -> None:
    parser = argparse.ArgumentParser(description="Calcula métricas verificadas para la skill de TikTok.")
    parser.add_argument("archivo", help="Ruta al archivo .csv o .json (scraper o TikTok Studio).")
    parser.add_argument("--cuenta", type=str, default=None, help="Filtrar por una cuenta concreta.")
    parser.add_argument("--fecha-corte", type=str, default=None, help="Fecha de corte YYYY-MM-DD (defecto: fecha de captura más reciente del archivo o fecha actual).")
    parser.add_argument("--capturado", type=lambda s: datetime.strptime(s,"%Y-%m-%d"), help="Fecha real del archivo si faltan fechas de captura")
    parser.add_argument("--json", action="store_true", help="Imprimir salida en formato JSON.")
    parser.add_argument("--guardar", type=str, default=None, help="Ruta opcional para guardar el informe.")
    args = parser.parse_args()

    ruta = Path(args.archivo)
    if not ruta.exists():
        print(f"[ERROR] No existe el archivo: {ruta}", file=sys.stderr)
        sys.exit(1)

    registros = cargar_registros(ruta)
    if not registros:
        print("[ERROR] No se encontraron filas con vistas válidas.", file=sys.stderr)
        sys.exit(2)

    if args.capturado:
        for r in registros:
            if r["fecha_captura_dt"] is None:
                r["fecha_captura_dt"] = args.capturado
    if args.cuenta:
        objetivo = args.cuenta.strip().lstrip("@").lower()
        registros = [r for r in registros if r["cuenta"].lower() == objetivo]
        if not registros:
            print(f"[ERROR] No hay registros para la cuenta @{objetivo}.", file=sys.stderr)
            sys.exit(2)

    if args.fecha_corte:
        fecha_corte = datetime.strptime(args.fecha_corte, "%Y-%m-%d")
        registros = [r for r in registros if r["fecha_captura_dt"] is not None]
    else:
        fechas_captura = [r["fecha_captura_dt"] for r in registros if r["fecha_captura_dt"]]
        fechas_pub = [r["fecha_dt"] for r in registros if r["fecha_dt"]]
        if fechas_captura:
            fecha_corte = max(fechas_captura)
        else:
            hoy = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            fecha_corte = hoy

    agrupados: dict[str, list[dict]] = {}
    for r in registros:
        agrupados.setdefault(r["cuenta"], []).append(r)

    resultados = []
    for c, filas in agrupados.items():
        if any((not r["fecha_captura_dt"] or r["fecha_captura_dt"].date() <= fecha_corte.date())
               and (not r["fecha_dt"] or r["fecha_dt"].date() <= fecha_corte.date()) for r in filas):
            resultados.append(analizar_cuenta(c, filas, fecha_corte))
    if not resultados:
        parser.exit(2, "Sin observaciones para la fecha de corte.\n")

    salida = json.dumps(resultados, ensure_ascii=False, indent=2) if args.json else formatear_markdown(resultados)
    if args.guardar:
        Path(args.guardar).write_text(salida, encoding="utf-8")
        print(f"[OK] Informe guardado en {args.guardar}")
    else:
        print(salida)


if __name__ == "__main__":
    main()
