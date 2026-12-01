"""Trabajo diario opcional. Captura sin IA y entrega el informe cuando corresponde."""
import argparse
import os
from pathlib import Path
import re
import smtplib
import ssl
import subprocess
import sys
from email.message import EmailMessage

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cuenta")
    fuente = parser.add_mutually_exclusive_group(required=True)
    fuente.add_argument("--extraer",action="store_true")
    fuente.add_argument("--archivo",type=Path)
    parser.add_argument("--correo",action="store_true")
    args = parser.parse_args()
    cuenta = args.cuenta.lower().lstrip("@")
    if not re.fullmatch(r"[a-z0-9_][a-z0-9_.]{0,23}",cuenta):
        parser.error("Usuario inválido.")
    base = Path(__file__).resolve().parent
    estado = Path(os.environ.get("TIKTOK_ASESOR_HOME",Path.home()/".tiktok-asesor"))/("cuenta-"+cuenta)
    import json
    ficha = json.loads((estado/"memoria.json").read_text("utf-8"))
    if ficha.get("pausado"):
        print("Pausado.")
        return
    archivo = args.archivo
    if args.extraer:
        datos = estado/"capturas"
        subprocess.run([sys.executable,str(base/"setup_y_extraer.py"),cuenta,"--salida",str(datos)],check=True)
        archivo = datos/("historico_"+cuenta+".csv")
    proceso = subprocess.run([sys.executable,str(base/"ciclo.py"),"revisar",cuenta,"--archivo",str(archivo)],
                             check=True,text=True,encoding="utf-8",capture_output=True,env={**os.environ,"PYTHONIOENCODING":"utf-8"})
    print(proceso.stdout.strip())
    if not args.correo:
        return
    # Deliver the latest pending local report, including after a temporary connection failure.
    informes = sorted(estado.glob("????-??-??.md"))
    if not informes:
        return
    informe = informes[-1]
    marca = informe.with_suffix(".enviado")
    if marca.exists():
        return
    mensaje = EmailMessage()
    mensaje["From"],mensaje["To"] = os.environ["ASESOR_FROM"], os.environ["ASESOR_TO"]
    mensaje["Subject"] = f"La próxima decisión · @{cuenta} · {informe.stem}"
    mensaje["Message-ID"] = f"<{cuenta}.{informe.stem}@asesor.local>"
    mensaje.set_content(informe.read_text("utf-8"))
    with smtplib.SMTP_SSL(os.environ["SMTP_HOST"],int(os.getenv("SMTP_PORT","465")),timeout=25,
                          context=ssl.create_default_context()) as server:
        server.login(os.environ["SMTP_USER"],os.environ["SMTP_PASSWORD"])
        try:
            with marca.open("x") as f:
                f.write("Intento de entrega. Verificar el buzón antes de reintentar.")
        except FileExistsError:
            return
        server.send_message(mensaje)
    marca.write_text("Aceptado por el servidor SMTP.",encoding="utf-8")

if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,KeyError,subprocess.CalledProcessError) as exc:
        sys.exit(f"Trabajo interrumpido: {exc}")
