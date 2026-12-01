# La próxima decisión · Asesor quincenal de TikTok

Skill de Python para revisar los resultados de una cuenta, elegir una acción y comprobar en la siguiente entrega si ha compensado. El cálculo local funciona con Python 3.10+ y su biblioteca estándar. Incluye exportaciones de TikTok Studio, extractor opcional para perfiles públicos y entrega local o por correo.

## Analizador original de TikTok

[TikTok Account Analytics](https://github.com/fer-oconnor/e-tiktok-account-analytics/tree/legacy-analytics) genera un informe HTML y tablas para Power BI a partir de archivos JSON o CSV de Apify. Su código y sus instrucciones están disponibles en la etiqueta `legacy-analytics`.

## Probar sin cuenta ni credenciales

Desde la carpeta del proyecto:

```sh
python scripts/calcular_metricas.py examples/demo.csv
python scripts/ciclo.py configurar demo --objetivo clics --dias 14
python scripts/diario.py demo --archivo examples/demo.csv
python scripts/ciclo.py memoria demo
```

La demo usa cuatro carruseles ficticios medidos a siete días. El cuarto tiene 300 vistas y nueve comentarios. Para usar la skill en Codex, copia el proyecto en una carpeta llamada `tiktok-asesor-quincenal` dentro de `~/.agents/skills/` o de `.agents/skills/` en tu proyecto. Abre el agente y pide «Usa la skill de TikTok con mi exportación y mis dos horas disponibles». El campo semántico de objetivos y las ideas de publicación las interpreta el agente siguiendo SKILL.md.

## Con datos reales

Importa CSV o JSON con una fila por publicación o captura. Para CSV de Studio sin fecha de observación, aporta la fecha real con `--capturado AAAA-MM-DD` al calcular las métricas. Para reconstruir un periodo pasado usa además `--fecha-corte AAAA-MM-DD`. Las observaciones sin fecha verificable se excluyen del corte explícito. Para el trabajo diario incluye la columna fecha_captura en el archivo si conoces su valor.

El extractor se ejecuta con `python scripts/setup_y_extraer.py @usuario --limite 20`. Instala yt-dlp en un entorno virtual local cuando es necesario. La disponibilidad de vídeos, carruseles y contadores depende del acceso público que TikTok conceda. Si falla la recogida, importa una exportación. Los lanzadores de Windows y macOS permiten ejecutar el flujo manual.

Los contadores admiten enteros y separadores de miles como 1.250 o 1,250. Los campos opcionales clics, conversiones y horas deben corresponder a la misma publicación. Las filas identificadas como métricas de recurso o cuenta quedan fuera de las tasas por pieza. Las recomendaciones de bajo alcance exigen al menos cuatro piezas orgánicas del mismo formato, con 100 vistas o más, observadas a 7–8 días o a 28–32 días. El motor puede describir la cuenta aunque falte evidencia comparable.

## Automatizar y seguir una decisión

Configura primero la cuenta con ciclo.py. Programa una ejecución diaria de `python /ruta/scripts/diario.py mi_cuenta --extraer` en el Programador de tareas de Windows o en cron. Usa rutas absolutas y la misma cuenta del sistema. Con una exportación que actualices por otros medios, sustituye --extraer por --archivo y su ruta. La recogida funciona sin llamadas a modelos. El primer informe se genera al arrancar con datos. Después se revisa cada 14 o 30 días. Sin novedades ni prueba abierta se omite la entrega. El agente puede preparar borradores personalizados a partir del informe.

El estado privado y los informes Markdown se guardan en `~/.tiktok-asesor/`; TIKTOK_ASESOR_HOME admite otra ruta. Configura un solo trabajo por cuenta. Para correo añade `--correo` y define SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, ASESOR_FROM y ASESOR_TO en el entorno privado del trabajo. Usa SMTP sobre TLS. Ante un envío incierto, comprueba el buzón antes de retirar la marca .enviado. Un archivo local queda disponible aunque falle la entrega.

```sh
python scripts/ciclo.py aceptar demo --accion "Cambiar la portada" --criterio "Comparar clics por mil al séptimo día" --fecha 2027-01-15 --alternativa "Crear otra serie"
python scripts/ciclo.py cerrar demo --resultado "Anotar resultado, muestra y coste observados"
python scripts/ciclo.py pausar demo
python scripts/ciclo.py reanudar demo
```

Sustituye los textos y fechas de ejemplo por los reales. Para revisión mensual usa configurar con --dias 30. La fecha de medición puede caer entre dos entregas. Si el proceso termina abruptamente, verifica que esté detenido antes de retirar su directorio vacío en-uso.

## Verificar

`python -m unittest discover -s tests -v` ejecuta las pruebas locales con datos ficticios. El extractor en vivo y el envío real de correo requieren acceso externo.
