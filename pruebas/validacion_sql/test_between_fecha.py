# -*- coding: utf-8 -*-
"""BETWEEN con un límite sin hora (usuaria, 10-11 dic., PRB10 Logistica.PA_BienesAsegurados_Sel_Bienes L38). Probado en
SQLEXPRESS: con una columna DATETIME se pierden los registros del último día después de las 00:00. Si el tipo de la
columna se conoce (temporal creada aquí), alto; si es una tabla física, bajo y «validar». Pidió probar todos los casos."""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)
SEGURO, VALIDAR = ("BETWEEN_FECHA_SIN_HORA", "alto"), ("BETWEEN_FECHA_VALIDAR", "bajo")
FISICA = "SELECT A.n FROM dbo.Bien A WHERE A.dFechaRegistro BETWEEN @dIni AND "
TEMPORAL = "CREATE TABLE #F (n INT, dFecha DATETIME, dDia DATE, cFecha CHAR(8));\nSELECT n FROM #F WHERE "

LIMITES_SIN_HORA = [
    "@dFin", "(@dFin)", "'20261031'", "'2026-10-31'", "'20261031 00:00:00'", "'2026-10-31T00:00'", "CAST(GETDATE() AS DATE)", "CONVERT(DATE, @dtFin)",
    "TRY_CAST(@cLargo AS DATE)", "EOMONTH(@dIni)", "EOMONTH(GETDATE(), -1)", "DATEFROMPARTS(2026, 10, 31)",
    "DATEADD(DAY, -1, @dFin)", "DATEADD(MONTH, 1, @dFin)", "ISNULL(@dFin, '20991231')", "COALESCE(@dFin, EOMONTH(@dIni))",
    "CAST(@dFin AS DATETIME)", "CAST(CAST(GETDATE() AS DATE) AS DATETIME)", "CONVERT(VARCHAR(8), @dtFin, 112)",
    "CONVERT(CHAR(10), GETDATE(), 120)", "@cFin", "IIF(@n = 1, @dFin, EOMONTH(@dIni))",
]
LIMITES_QUE_NO = [
    "@dtFin", "GETDATE()", "'20261031 23:59:59'", "'2026-10-31T23:59:59.997'", "DATEADD(DAY, 1, @dFin)", "DATEADD(dd, 1, @dFin)",
    "CAST(DATEADD(DAY, 1, GETDATE()) AS DATE)", "DATEADD(DAY, @n, @dFin)", "DATEADD(SECOND, -1, DATEADD(DAY, 1, @dtFin))",
    "DATEADD(MILLISECOND, -3, CAST(@dFin AS DATETIME))", "CONVERT(VARCHAR(8), @dtFin, 112) + ' 23:59:59'", "ISNULL(@dFin, GETDATE())",
    "@cLargo", "A.dFechaFinal", "CONVERT(VARCHAR(20), @dtFin, 120)", "(SELECT MAX(dFecha) FROM dbo.Cierre)",
]


def _between(cuerpo):
    codigo = ("CREATE PROCEDURE dbo.PA_X @dIni DATE, @dFin DATE, @dtFin DATETIME, @cFin VARCHAR(8), @cLargo VARCHAR(30), @n INT\nAS\n"
              f"BEGIN\n{cuerpo};\nEND")
    return [h for h in validar_estructura(codigo) or [] if h.regla.startswith("BETWEEN_")]


def _reglas(cuerpo):
    return [(h.regla, h.severidad.value) for h in _between(cuerpo)]


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class BetweenFechaTest(unittest.TestCase):

    def test_limites_sin_hora(self):
        for limite in LIMITES_SIN_HORA:
            with self.subTest(limite=limite):
                self.assertEqual(_reglas(FISICA + limite), [VALIDAR])
                self.assertEqual(_reglas(f"{TEMPORAL}dFecha BETWEEN @dIni AND {limite}"), [SEGURO])

    def test_limites_que_no_pierden_el_ultimo_dia(self):
        for limite in LIMITES_QUE_NO:
            with self.subTest(limite=limite):
                self.assertEqual(_reglas(FISICA + limite), [])

    def test_variables_del_procedimiento(self):
        for antes, sale in (
            ("DECLARE @d DATETIME = '20261031'", True),
            ("DECLARE @d DATETIME\nSET @d = CAST(GETDATE() AS DATE)", True),
            ("DECLARE @d DATETIME\nSELECT @d = EOMONTH(@dIni)", True),
            ("DECLARE @d DATE = @dtFin", True),
            ("DECLARE @d DATE = DATEADD(DAY, 1, @dFin)", False),            # ya es el día siguiente
            ("DECLARE @d DATE = @dFin\nSET @d = DATEADD(DAY, 1, @d)", False),
            ("DECLARE @d DATETIME = GETDATE()", False),
            ("DECLARE @d DATETIME = '20261031'\nSET @d = GETDATE()", False),
            ("DECLARE @d DATETIME = '20261031'\nEXEC dbo.PA_Y @dSalida = @d OUTPUT", False),
            ("DECLARE @d DATETIME = NULL", False),
            ("DECLARE @d DATETIME = '20261031'\nSET @d = DATEADD(SECOND, 86399, @d)", False),
        ):
            with self.subTest(antes=antes):
                self.assertEqual(bool(_reglas(f"{antes}\n{FISICA}@d")), sale)

    def test_parametro_ajustado_antes(self):
        self.assertEqual(_reglas(f"SET @dFin = DATEADD(DAY, 1, @dFin)\n{FISICA}@dFin"), [])

    def test_columnas(self):
        for consulta, espera in (
            ("SELECT dFechaRegistro FROM dbo.Bien WHERE dFechaRegistro BETWEEN @dIni AND @dFin", [VALIDAR]),
            # sin alias y con varias tablas físicas (el caso real)
            ("SELECT A.n FROM dbo.Bien A JOIN dbo.C C ON C.n = A.n WHERE dFechaRegistro BETWEEN @dIni AND @dFin", [VALIDAR]),
            ("SELECT A.n FROM dbo.Mov A WHERE A.dfecmov BETWEEN @dIni AND @dFin", [VALIDAR]),
            ("SELECT A.n FROM dbo.Mov A WHERE A.[FechaHora] BETWEEN @dIni AND @dFin", [VALIDAR]),
            ("SELECT A.n FROM dbo.Mov A JOIN dbo.B B ON B.n = A.n AND B.dFecha BETWEEN @dIni AND @dFin", [VALIDAR]),
            ("SELECT CASE WHEN A.dFecha BETWEEN @dIni AND @dFin THEN 1 ELSE 0 END AS n FROM dbo.Mov A", [VALIDAR]),
            ("DELETE FROM dbo.Mov WHERE dFecha BETWEEN @dIni AND @dFin", [VALIDAR]),
            ("UPDATE A SET A.n = 1 FROM dbo.Mov A WHERE A.dFecha BETWEEN @dIni AND @dFin", [VALIDAR]),
            # texto o número AAAAMMDD, o una fecha que nunca lleva hora
            ("SELECT A.n FROM dbo.Mov A WHERE A.cFecha BETWEEN '20261001' AND '20261031'", []),
            ("SELECT A.n FROM dbo.Mov A WHERE A.nFecha BETWEEN '20261001' AND '20261031'", []),
            ("SELECT A.n FROM dbo.Mov A WHERE A.Codigo BETWEEN '20261001' AND '20261031'", []),
            ("SELECT A.n FROM dbo.Persona A WHERE A.dPersNacimiento BETWEEN @dIni AND @dFin", []),
            # la columna ya se pasa a fecha
            ("SELECT A.n FROM dbo.Mov A WHERE CAST(A.dFecha AS DATE) BETWEEN @dIni AND @dFin", []),
            ("SELECT A.n FROM dbo.Mov A WHERE A.dFecha >= @dIni AND A.dFecha < DATEADD(DAY, 1, @dFin)", []),
            # subconsulta, CTE o temporal que no se crea aquí: no se sabe qué columna es
            ("SELECT X.n FROM (SELECT n, CAST(dFecha AS DATE) AS dFecha FROM dbo.Mov) X WHERE X.dFecha BETWEEN @dIni AND @dFin", []),
            ("WITH X AS (SELECT n, dFecha FROM dbo.Mov) SELECT n FROM X WHERE dFecha BETWEEN @dIni AND @dFin", []),
            ("SELECT n FROM #Otra WHERE dFecha BETWEEN @dIni AND @dFin", []),
            (TEMPORAL + "dDia BETWEEN @dIni AND @dFin", []),
            (TEMPORAL + "cFecha BETWEEN '20261001' AND '20261031'", []),
            # sin alias, con una temporal que sí tiene la columna
            ("CREATE TABLE #F (n INT, dDia DATE);\nSELECT A.n FROM #F F JOIN dbo.Mov A ON A.n = F.n WHERE dDia BETWEEN @dIni AND @dFin", []),
            ("SELECT A.n FROM dbo.Mov A WHERE @dtFin BETWEEN A.dInicio AND A.dFin", []),
        ):
            with self.subTest(consulta=consulta):
                self.assertEqual(_reglas(consulta), espera)

    def test_mensajes(self):
        self.assertEqual(_between(FISICA + "@dFin")[0].mensaje, (
            "Se identificó un BETWEEN sobre la fecha A.dFechaRegistro con un límite sin hora (@dFin). Se recomienda validar "
            "si la columna guarda hora y, de ser así, usar >= fecha inicial y < día siguiente a la final, ya que se "
            "perderían los registros del último día."))
        varios = _between("SELECT A.n FROM dbo.A A WHERE A.dPago BETWEEN @dIni AND @dFin OR A.dMov BETWEEN @dIni AND @dFin")
        self.assertEqual([h.mensaje for h in varios], [
            "Se identificaron 2 BETWEEN sobre fechas con un límite sin hora: A.dPago (hasta @dFin) y A.dMov (hasta @dFin). Se "
            "recomienda validar si las columnas guardan hora y, de ser así, usar >= fecha inicial y < día siguiente a la "
            "final, ya que se perderían los registros del último día."])


if __name__ == "__main__":
    unittest.main()
