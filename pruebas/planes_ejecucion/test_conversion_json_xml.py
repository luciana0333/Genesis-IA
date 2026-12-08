"""Conversiones implícitas de valores que vienen de un JSON o un XML (usuaria, 7 dic.).

Lo que se lee con OPENJSON … WITH, OPENXML o .nodes()/.value() llega siempre como texto y SQL Server lo convierte al
tipo de la columna destino: no se muestra, ni en los riesgos de Genesis ni en la alerta de SQL Server. Planes reales de
SQL Server Express (recursos/json_xml_*.sqlplan):
  1) INSERT … SELECT … FROM OPENJSON(@cJson) WITH (… NVARCHAR(13)) a VARCHAR(13)  (caso de la captura de la usuaria)
  2) OPENJSON de texto a DATETIME y DECIMAL (SQL Server alerta CardinalityEstimate)
  3) XML con .nodes()/.value()
  4) OPENXML
  5) OPENJSON con CROSS JOIN a una temporal
  6) columna real DECIMAL(10,6) a DECIMAL(18,2): se sigue marcando.
"""

import unittest
from pathlib import Path

from app.analizadores.planes_ejecucion.riesgos_genesis import riesgos_genesis
from app.analizadores.planes_ejecucion.servicio import analizar_plan_completo

RECURSOS = Path(__file__).parent / "recursos"


def _conversiones(numero: int, area: str):
    contenido = (RECURSOS / f"json_xml_{numero}.sqlplan").read_bytes()
    resultado = analizar_plan_completo(f"json_xml_{numero}.sqlplan", contenido, area, None)
    return [h["regla"] for h in resultado["hallazgos"] if "CONVERSION" in h["regla"] or "TEXTO" in h["regla"]]


def _sentencia(predicados, advertencias=()):
    return [{"numero": 1, "tipo": "INSERT", "nodos": [
        {"id": "3", "fisica": "Compute Scalar", "objeto": "", "advertencias": list(advertencias),
         "predicados": predicados},
        {"id": "5", "fisica": "Table Scan", "objeto": "[OPENJSON_EXPLICIT]", "filasLeidas": 50_000,
         "filasReales": 10, "advertencias": [], "predicados": []}]}]


class ConversionJsonXmlTest(unittest.TestCase):
    def test_planes_reales_de_json_y_xml_no_se_marcan(self):
        for area in ("negocio", "reporte"):
            for numero in (1, 2, 3, 4, 5):
                with self.subTest(area=area, plan=numero):
                    self.assertEqual(_conversiones(numero, area), [])

    def test_columna_de_una_tabla_se_sigue_marcando(self):
        for area in ("negocio", "reporte"):
            with self.subTest(area=area):
                self.assertEqual(_conversiones(6, area), ["CONVERSION_COLUMNA_A_DESTINO"])

    def test_las_tres_reglas_de_genesis(self):
        casos = {
            "al guardar": [{"nombre": "Defined Values", "texto":
                            "[Expr1003] = Scalar Operator(CONVERT_IMPLICIT(varchar(13),OPENJSON_EXPLICIT.[cPersCod],0))"}],
            "columna de texto a fecha": [{"nombre": "Defined Values", "texto":
                                         "[Expr1003] = Scalar Operator(CONVERT_IMPLICIT(datetime,OPENJSON_DEFAULT.[cFecha],0))"}],
            "en un filtro": [{"nombre": "Predicate", "texto":
                              "CONVERT_IMPLICIT(int,OPENJSON_EXPLICIT.[nId],0)=[@nId]"}],
            "OPENXML": [{"nombre": "Defined Values", "texto":
                         "[Expr1003] = Scalar Operator(CONVERT_IMPLICIT(varchar(13),[OpenXML].[c],0))"}],
        }
        for caso, predicados in casos.items():
            with self.subTest(caso=caso):
                self.assertEqual(riesgos_genesis(_sentencia(predicados)), [])

    def test_tabla_que_solo_se_parece_se_sigue_marcando(self):
        predicados = [{"nombre": "Defined Values", "texto":
                       "[Expr1003] = Scalar Operator(CONVERT_IMPLICIT(varchar(13),[dbo].[OpenXMLLog].[cPersCod],0))"}]
        self.assertEqual([h.regla for h in riesgos_genesis(_sentencia(predicados))], ["CONVERSION_COLUMNA_A_DESTINO"])


if __name__ == "__main__":
    unittest.main()
