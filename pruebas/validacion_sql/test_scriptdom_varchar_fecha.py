"""VARCHAR sin tamaño al convertir fechas (usuaria, 18 nov.).

CONVERT(VARCHAR, fecha, 103) siempre da 10 caracteres: no se corta, así que va aparte y en nivel bajo, con el texto
de la usuaria. Los largos de cada formato se midieron en SQL Server con DATETIME, DATETIME2(7), DATETIMEOFFSET(7),
DATE, TIME(7) y SMALLDATETIME: los formatos que pasan de 30 (121, 109…) sí se cortan y siguen en «VARCHAR sin tamaño».
"""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura
from app.analizadores.scriptdom_mensajes import LARGO_POR_FORMATO_DE_FECHA

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)


def _varchar(sql):
    return [h for h in validar_estructura(sql) if h.regla.startswith("VARCHAR_SIN_TAMANO")]


class LargosTest(unittest.TestCase):
    def test_ningun_formato_corto_pasa_de_30(self):
        self.assertTrue(all(largo <= 30 for largo in LARGO_POR_FORMATO_DE_FECHA.values()))
        # Los que sirven también para números (0-3, 126) y los que pasan de 30 no están.
        for estilo in (0, 1, 2, 3, 9, 13, 21, 25, 109, 113, 121, 126, 130, 131):
            self.assertNotIn(estilo, LARGO_POR_FORMATO_DE_FECHA)


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no está en esta PC (viene con SSMS)")
class VarcharFechaTest(unittest.TestCase):
    def test_un_caso_con_el_texto_de_la_usuaria(self):
        hallazgos = _varchar("SELECT CONVERT(VARCHAR, N.dtRegistro, 103) AS cFecha FROM dbo.NetConciliaciones N")
        self.assertEqual([(h.regla, h.severidad.value) for h in hallazgos], [("VARCHAR_SIN_TAMANO_FECHA", "bajo")])
        self.assertEqual(
            hallazgos[0].mensaje,
            "Se identificó un caso de CONVERT(VARCHAR, ..., 103) sin especificar el tamaño del tipo de dato. "
            "Se recomienda especificar el tamaño de VARCHAR según el formato de fecha utilizado, por ejemplo, "
            "VARCHAR(10) para el formato 103, a fin de definir explícitamente la longitud del resultado.",
        )

    def test_tres_casos_en_una_frase_y_lineas_aparte(self):
        sql = ("SELECT CONVERT(VARCHAR, N.dtRegistro, 103),\n       CONVERT(VARCHAR, O.dtRegistro, 103),\n"
               "       CONVERT(VARCHAR, P.dtRegistro, 103)\nFROM dbo.A N, dbo.B O, dbo.C P")
        hallazgo = _varchar(sql)[0]
        self.assertTrue(hallazgo.mensaje.startswith(
            "Se identificaron 3 casos de CONVERT(VARCHAR, ..., 103) sin especificar el tamaño del tipo de dato. "))
        self.assertNotIn("línea", hallazgo.mensaje)  # las líneas van arriba, en la tarjeta
        self.assertEqual(hallazgo.lineas, [1, 2, 3])

    def test_formatos_distintos_se_nombran_una_vez(self):
        sql = "SELECT CONVERT(VARCHAR, GETDATE(), 103), CONVERT(VARCHAR, GETDATE(), 103), CONVERT(NVARCHAR, GETDATE(), 112)"
        self.assertIn("3 casos de CONVERT(VARCHAR, ..., 103) y CONVERT(NVARCHAR, ..., 112) sin especificar",
                      _varchar(sql)[0].mensaje)

    def test_sigue_en_alto_lo_que_si_se_puede_cortar(self):
        for sql in ("SELECT CAST(@cTexto AS VARCHAR)",                  # sin formato
                    "SELECT CONVERT(VARCHAR, @cTexto)",
                    "SELECT CONVERT(VARCHAR, SYSDATETIMEOFFSET(), 121)",  # 121 llega a 34 caracteres
                    "SELECT CONVERT(VARCHAR, @nMonto, 1)",              # formato que también es de números
                    "SELECT CONVERT(VARCHAR, GETDATE(), @nFormato)",    # formato en variable: no se sabe cuál es
                    "DECLARE @c VARCHAR = 'x'"):                        # al declarar
            with self.subTest(sql=sql):
                self.assertEqual([(h.regla, h.severidad.value) for h in _varchar(sql)], [("VARCHAR_SIN_TAMANO", "alto")])

    def test_fecha_sin_formato_no_se_observa(self):
        # Usuaria, 2 dic. (Captaciones.AperLoteE_InsCuentaCts_SP L375): una fecha sin formato no pasa de 30 caracteres.
        casos = {
            "el caso real": "DECLARE @dFecha DATETIME = GETDATE()\n"
                            "SET @dFecha = (SELECT CONVERT(DATETIME,(CONVERT(VARCHAR,(CAST(@dFecha AS DATE))) + ' ' "
                            "+ CONVERT(VARCHAR(8),GETDATE(),108)),121))",
            "CAST a DATETIME2": "SELECT CAST(CAST(@x AS DATETIME2) AS VARCHAR)",
            "CONVERT a TIME": "SELECT CONVERT(NVARCHAR, CONVERT(TIME, @x))",
            "variable DATE": "DECLARE @d DATE = GETDATE()\nSELECT CAST(@d AS VARCHAR)",
            "variable SMALLDATETIME": "DECLARE @d SMALLDATETIME = GETDATE()\nSELECT CONVERT(VARCHAR, @d)",
            "GETDATE()": "SELECT CONVERT(VARCHAR, GETDATE())",
            "SYSDATETIME()": "SELECT CAST(SYSDATETIME() AS VARCHAR)",
            "CURRENT_TIMESTAMP": "SELECT CAST(CURRENT_TIMESTAMP AS VARCHAR)",
            "EOMONTH": "SELECT CAST(EOMONTH(GETDATE()) AS VARCHAR)",
            "parámetro DATETIME": "CREATE PROCEDURE dbo.P @dFec DATETIME AS SELECT CONVERT(VARCHAR, @dFec)",
            "CHAR sin tamaño": "SELECT CONVERT(CHAR, CAST(@x AS DATE))",
            # FluGenSol_InsPropuesta_SP L209: la fecha sale de una subconsulta.
            "subconsulta que devuelve una fecha": "SELECT CONVERT(VARCHAR,(SELECT CONVERT(DATE,nConsSisValor,103) "
                                                  "FROM DBO.ConstSistema WITH(NOLOCK) WHERE nConsSisCod = 16))",
        }
        for caso, sql in casos.items():
            with self.subTest(caso=caso):
                self.assertEqual(_varchar(sql), [], sql)

    def test_fecha_que_se_corta_o_no_se_sabe_sigue_en_alto(self):
        casos = {
            # Probado en SQL Server: 2026-12-02 21:38:32.7428996 -0 (pierde la zona horaria -05:00).
            "DATETIMEOFFSET": "SELECT CONVERT(VARCHAR, SYSDATETIMEOFFSET())",
            "variable DATETIMEOFFSET": "DECLARE @d DATETIMEOFFSET = SYSDATETIMEOFFSET()\nSELECT CAST(@d AS VARCHAR)",
            "CAST a DATETIMEOFFSET": "SELECT CAST(CAST(@x AS DATETIMEOFFSET) AS VARCHAR)",
            "variable sin declarar (no se sabe el tipo)": "SELECT CONVERT(VARCHAR, @dFecha)",
            "variable de texto con prefijo d": "DECLARE @dFecha VARCHAR(50) = 'x'\nSELECT CAST(@dFecha AS VARCHAR)",
            "columna (no se sabe el tipo)": "SELECT CONVERT(VARCHAR, dFecha) FROM dbo.T",
            "DATEADD (devuelve el tipo de lo que recibe)": "SELECT CONVERT(VARCHAR, DATEADD(DAY, 1, @x))",
            "fecha concatenada con texto": "SELECT CAST(CAST(@x AS DATE) + 'abc' AS VARCHAR)",
            "función propia con el mismo nombre": "SELECT CONVERT(VARCHAR, dbo.GETDATE())",
            "subconsulta que devuelve texto": "SELECT CONVERT(VARCHAR,(SELECT cNombre FROM dbo.T WHERE nId = 1))",
            "subconsulta con DATETIMEOFFSET": "SELECT CONVERT(VARCHAR,(SELECT SYSDATETIMEOFFSET()))",
        }
        for caso, sql in casos.items():
            with self.subTest(caso=caso):
                self.assertEqual([(h.regla, h.severidad.value) for h in _varchar(sql)],
                                 [("VARCHAR_SIN_TAMANO", "alto")], sql)

    def test_con_tamano_no_se_marca(self):
        self.assertEqual(_varchar("SELECT CONVERT(VARCHAR(10), GETDATE(), 103), CONVERT(VARCHAR(19), GETDATE(), 120)"), [])


if __name__ == "__main__":
    unittest.main()
