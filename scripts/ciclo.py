"""Revisión periódica por cuenta. Solo requiere la biblioteca estándar."""
import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median

from calcular_metricas import analizar_cuenta, cargar_registros
from setup_y_extraer import guardar_atomico

def guardar(ruta, contenido):
    with guardar_atomico(ruta, "utf-8") as f:
        f.write(contenido)

def decision(informe, ficha):
    prueba = ficha.get("prueba")
    if prueba:
        return ("Revisar la prueba «" + prueba["accion"] + "»",
                f"Criterio acordado: {prueba['criterio']}. Medir el {prueba['fecha']}.")
    campo = ficha["objetivo"]
    if campo in ("clics", "conversiones"):
        cobertura = informe["comercial"][campo]
        if not cobertura["piezas_con_dato"]:
            return ("Medir el resultado de una publicación",
                    f"Vincular la próxima publicación con un enlace o registro atribuible y comprobar los {campo} a siete días.")
    if informe["joyas_ocultas"]:
        joya = informe["joyas_ocultas"][0]
        return (f"Probar una nueva apertura para la pieza {joya['id']}",
                f"Conservar el tema y el formato. Comparar {campo} a {joya['ventana_dias']} días. La señal inicial de interacción procede de {joya['n_comparables']} piezas comparables.")
    return ("Preparar una referencia para la próxima publicación",
            f"Registrar el formato, los minutos de producción y {campo} al séptimo día. Revisar una pieza similar antes de dedicar más tiempo.")

def revisar(args, carpeta, ficha, hoy):
    if ficha.get("pausado"):
        return "Pausado."
    if ficha.get("siguiente", "") > hoy.isoformat():
        return "Próxima revisión: " + ficha["siguiente"]
    filas = [r for r in cargar_registros(args.archivo) if r["cuenta"].casefold()==args.cuenta]
    if not filas:
        raise ValueError("El archivo no contiene publicaciones válidas de esta cuenta.")
    informe = analizar_cuenta(args.cuenta, filas, datetime.combine(hoy, datetime.min.time()))
    # Excluir indicadores del calendario al detectar novedades.
    cambios = [{k:v for k,v in r.items() if k not in ("fecha_captura_dt","fecha_dt")} for r in filas
               if not r["fecha_captura_dt"] or r["fecha_captura_dt"].date()<=hoy]
    firma = hashlib.sha256(json.dumps([cambios,informe["joyas_ocultas"],ficha["objetivo"],ficha.get("historial", [])],
                                      sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    ficha["siguiente"] = (hoy + timedelta(days=ficha["dias"])).isoformat()
    if firma == ficha.get("firma") and not ficha.get("prueba"):
        return "Sin novedades."
    ficha["firma"] = firma
    accion, detalle = decision(informe, ficha)
    anterior = ficha["historial"][-1]["resultado"] if ficha["historial"] else "Primera revisión sin resultado registrado."
    pendientes = ficha.get("prueba")
    if pendientes:
        anterior = f"Pendiente: {pendientes['accion']}. Fecha de medición: {pendientes['fecha']}."
    evidencia = f"{informe['n_videos']} publicaciones. Mediana de {informe['mediana_vistas']} vistas. {informe['maduros_7d']} piezas medidas a partir de siete días."
    if ficha["objetivo"] in informe["comercial"]:
        m = informe["comercial"][ficha["objetivo"]]
        evidencia += f" {ficha['objetivo']}: cobertura de {m['piezas_con_dato']} piezas."
        if m["por_hora"] is not None:
            evidencia += f" Resultado por hora registrada: {m['por_hora']}."
    ruta = carpeta / (hoy.isoformat()+".md")
    nota = f"# Revisión de @{args.cuenta} · {hoy}\n\n**Prueba anterior.** {anterior}\n\n**Evidencia.** {evidencia}\n\n**Próxima decisión.** {accion}. {detalle}\n"
    guardar(ruta, nota)
    return str(ruta)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operacion", choices=["configurar","revisar","aceptar","cerrar","pausar","reanudar","memoria"])
    parser.add_argument("cuenta",type=lambda s:s.lstrip("@").lower())
    parser.add_argument("--archivo",type=Path)
    parser.add_argument("--objetivo",choices=["clics","conversiones","comentarios","compartidos","vistas"])
    parser.add_argument("--dias",type=int,choices=[14,30])
    for key in ["accion","criterio","fecha","resultado","alternativa"]:
        parser.add_argument("--"+key)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9_][a-z0-9_.]{0,23}",args.cuenta):
        parser.error("Identificador de cuenta inválido.")
    base = Path(os.environ.get("TIKTOK_ASESOR_HOME",Path.home()/".tiktok-asesor"))
    carpeta = base/("cuenta-"+args.cuenta)
    carpeta.mkdir(parents=True,exist_ok=True)
    bloqueo = carpeta/"en-uso"
    try:
        bloqueo.mkdir()
    except FileExistsError:
        parser.exit(2,"Otra ejecución utiliza la cuenta. Revisa el bloqueo local.\n")
    try:
        ruta = carpeta/"memoria.json"
        ficha = json.loads(ruta.read_text("utf-8")) if ruta.exists() else {"dias":14,"objetivo":"compartidos","historial":[]}
        op=args.operacion
        if not ruta.exists() and op!="configurar":
            parser.error("Configura la cuenta antes con configurar.")
        if op=="configurar":
            ficha.update({k:v for k,v in {"dias":args.dias,"objetivo":args.objetivo}.items() if v is not None})
        elif op=="memoria":
            print(json.dumps(ficha,ensure_ascii=False,indent=2))
            return
        elif op=="aceptar":
            if ficha.get("prueba") or not all((args.accion,args.criterio,args.fecha)):
                parser.error("Cierra la prueba abierta y proporciona --accion, --criterio y --fecha.")
            ficha["prueba"]={"accion":args.accion,"criterio":args.criterio,"fecha":date.fromisoformat(args.fecha).isoformat(),"alternativa":args.alternativa}
        elif op=="cerrar":
            if not args.resultado or not ficha.get("prueba"):
                parser.error("Se requiere una prueba abierta y --resultado.")
            ficha["historial"].append({**ficha.pop("prueba"),"resultado":args.resultado,"cierre":str(date.today())})
        elif op=="revisar":
            if not args.archivo:
                parser.error("Indica --archivo con la captura o histórico.")
            print(revisar(args,carpeta,ficha,date.today()))
        else:
            ficha["pausado"]=op=="pausar"
        guardar(ruta,json.dumps(ficha,ensure_ascii=False,indent=2))
    except (OSError,ValueError) as exc:
        parser.exit(2,str(exc)+"\n")
    finally:
        bloqueo.rmdir()

if __name__=="__main__":
    main()
