import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import calcular_metricas as m
import setup_y_extraer as e
import ciclo

class Pruebas(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir=Path(t.name)
        self.csv=self.dir/"mi_cuenta_2026-03-15.json"
    def evaluar(self,rows,corte="2026-03-15"):
        self.csv.write_text(json.dumps(rows),encoding="utf-8")
        return m.analizar_cuenta("mi_cuenta",m.cargar_registros(self.csv),datetime.fromisoformat(corte))
    def test_contadores(self):
        for valor, esperado in [("1.250",1250),("1,250",1250),("1,5K",1500),(-2,None),("Infinity",None)]:
            self.assertEqual(m.parsear_numero(valor,True),esperado)
        self.assertEqual(m.parsear_numero("1.250"),1.25)
    def test_ceros_y_ausentes(self):
        r=self.evaluar([{"id":"a","vistas":0},{"id":"b","vistas":100}])
        self.assertEqual(r["n_videos"],2)
        self.assertIsNone(r["mediana_com_x1k"])
        self.assertEqual(r["mediana_vistas"],50)
        self.assertEqual(m.cargar_registros(self.csv)[0]["cuenta"],"mi_cuenta")
    def test_corte(self):
        base={"id":"a","fecha":"2026-03-01"}
        r=self.evaluar([{**base,"fecha_captura":"2026-03-08","vistas":10},{**base,"fecha_captura":"2026-03-30","vistas":1000}])
        self.assertEqual(r["max_vistas"],10)
    def test_madurez_de_la_captura(self):
        r=self.evaluar([{"id":"a","fecha":"2026-03-01","fecha_captura":"2026-03-02","vistas":200}])
        self.assertEqual(r["maduros_7d"],0)
    def test_referencia(self):
        base={"fecha":"2026-03-01","fecha_captura":"2026-03-08","vistas":1000,"comentarios":2}
        rows=[{**base,"id":str(i)} for i in range(3)]
        rows.append({**base,"id":"destacada","vistas":300,"comentarios":9})
        self.assertEqual(self.evaluar(rows)["joyas_ocultas"][0]["id"],"destacada")
        rows[-1]["vistas"]=1
        self.assertFalse(self.evaluar(rows)["joyas_ocultas"])
        for r in rows:r["descripcion"]="#ad"
        self.assertIsNone(self.evaluar(rows)["mediana_com_x1k"])
    def test_historico(self):
        h=self.dir/"hist.csv"
        a={"cuenta":"demo","id":"uno","fecha_captura":"2026-03-08T10:00:00","vistas":100}
        e.actualizar_historico(h,[a,{**a,"fecha_captura":"2026-03-08T11:00:00","vistas":130}])
        e.actualizar_historico(h,[{**a,"vistas":105}])
        with h.open(encoding="utf-8-sig") as f: self.assertEqual([r["vistas"] for r in csv.DictReader(f)],["105","130"])
    def test_recurso_y_coste(self):
        r=self.evaluar([{"id":"a","vistas":100,"clics":10,"horas":0.5},{"id":"b","vistas":100,"clics":90,"attribution_level":"recurso"}])
        self.assertEqual(r["comercial"]["clics"]["por_hora"],20)
        self.assertEqual(r["comercial"]["clics"]["total_atribuido"],10)
    def test_ciclo_completo(self):
        env={**os.environ,"TIKTOK_ASESOR_HOME":str(self.dir),"PYTHONIOENCODING":"utf-8"}
        def cli(script,*args):
            return subprocess.check_output([sys.executable,str(ROOT/"scripts"/script),*args],env=env,encoding="utf-8").strip()
        cli("ciclo.py","configurar","demo","--objetivo","clics")
        daily=["demo","--archivo",str(ROOT/"examples/demo.csv")]
        self.assertTrue(Path(cli("diario.py",*daily)).is_file())
        self.assertIn("revisión",cli("diario.py",*daily))
        cli("ciclo.py","aceptar","demo","--accion","Portada","--criterio","Clics","--fecha","2027-01-15")
        cli("ciclo.py","cerrar","demo","--resultado","Inconcluso")
        self.assertEqual(json.loads(cli("ciclo.py","memoria","demo"))["historial"][0]["resultado"],"Inconcluso")
        cli("ciclo.py","pausar","demo")
        self.assertIn("Pausado",cli("diario.py",*daily))

if __name__=="__main__":
    unittest.main()
