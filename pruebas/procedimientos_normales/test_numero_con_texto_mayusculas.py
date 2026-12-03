"""
Número comparado con texto en nombres todo en mayúsculas (usuaria, 2 dic., dbo.CAPCARGOCTASAHORROS):
«NPRDESTADO NOT IN ('1300','1400','1500')». Solo en Procedimientos y siempre para validar (bajo): en los PA antiguos
no se revisaba y puede haber pasado. Reportes no cambia.
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_reportes import verificar_reporte

REGLA = "COLUMNA_NUMERICA_CON_TEXTO"


def _hallazgos(sql):
    return [h for h in verificar_procedimiento_normal(sql) if h.regla == REGLA]


class NumeroConTextoEnMayusculasTest(unittest.TestCase):
    def test_caso_real_not_in_en_mayusculas(self):
        sql = ("SELECT @n = A.NSALDO FROM PRODUCTO A INNER JOIN CAPTACIONES B ON A.CCTACOD = B.CCTACOD\n"
               "WHERE A.CCTACOD = @CCTACOD AND NPRDESTADO NOT IN ('1300','1400','1500')")
        hallazgos = _hallazgos(sql)
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].severidad.value, "bajo")
        self.assertIn("NPRDESTADO, de tipo numérico según su prefijo", hallazgos[0].mensaje)
        self.assertIn("(ej.: NPRDESTADO NOT IN (1300, 1400, 1500))", hallazgos[0].mensaje)

    def test_se_marca_en_mayusculas(self):
        casos = {
            "igual": "SELECT @n = nId FROM dbo.CONSTANTE WHERE NCONSCOD = '3001'",
            "IN": "SELECT @n = nId FROM dbo.PRODUCTO WHERE NPRDESTADO IN ('1000','1100')",
            "con alias": "SELECT @n = P.nId FROM dbo.PRODUCTO P WHERE P.NPRDESTADO = '1000'",
        }
        for caso, sql in casos.items():
            with self.subTest(caso=caso):
                self.assertEqual(len(_hallazgos(sql)), 1, sql)

    def test_no_se_marca(self):
        casos = {
            "texto en mayúsculas sin N (CCTACOD)": "SELECT @n = nId FROM dbo.PRODUCTO WHERE CCTACOD = '108012341000000001'",
            "valor que no es número": "SELECT @n = nId FROM dbo.PRODUCTO WHERE NESTADO = 'A'",
            "comparado con número": "SELECT @n = nId FROM dbo.PRODUCTO WHERE NPRDESTADO NOT IN (1300, 1400)",
            "N sola o muy corta": "SELECT @n = nId FROM dbo.T WHERE NX = '1'",
            "temporal con columna de texto": "CREATE TABLE #T (NCODIGO VARCHAR(10))\nSELECT @n = 1 FROM #T WHERE NCODIGO = '12'",
            "en el SELECT, no es filtro": "SELECT NPRDESTADO = '1000' FROM dbo.PRODUCTO",
        }
        for caso, sql in casos.items():
            with self.subTest(caso=caso):
                self.assertEqual(_hallazgos(sql), [], sql)

    def test_el_formato_de_siempre_sigue_igual(self):
        hallazgos = _hallazgos("SELECT @n = nId FROM dbo.Constante WHERE nConsCod = '3001'")
        self.assertEqual(len(hallazgos), 1)
        self.assertIn("(ej.: nConsCod = 3001)", hallazgos[0].mensaje)

    def test_reportes_no_cambia(self):
        sql = ("ALTER PROCEDURE dbo.PA_GDD_X_Sel AS\nBEGIN\n"
               " SELECT nId FROM dbo.PRODUCTO WITH (NOLOCK) WHERE NPRDESTADO NOT IN ('1300','1400')\nEND")
        self.assertNotIn(REGLA, [h.regla for h in verificar_reporte(sql)])
