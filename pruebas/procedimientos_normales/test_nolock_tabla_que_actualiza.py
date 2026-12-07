"""
NOLOCK en Procedimientos (usuaria, 1 dic., Bitbucket 001): no se sugiere NOLOCK en una tabla que el mismo procedimiento
ACTUALIZA o BORRA (saldo, estado, correlativo). Probado en su SQLEXPRESS: con NOLOCK se leyó un saldo de 6,000 que nunca
existió (el depósito hizo ROLLBACK; el saldo real era 1,000). Un INSERT a una tabla de registro (Mov, MovCap) no cuenta.
dbo.Producto (cuentas con saldo) pasa de «agregar» (medio) a «evaluar» (bajo). Reportes no cambia: ahí todo lleva NOLOCK.
"""

import re
import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_reportes import verificar_reporte

REGLAS_NOLOCK = {"NOLOCK_POR_EVALUAR", "CONSULTA_SIN_NOLOCK"}


def _menciona(sql: str, tabla: str) -> bool:
    """La tabla aparece con su nombre exacto (CAP_CTS_SUELDOS no cuenta dentro de CAP_CTS_SUELDOS_HISTORIAL)."""
    patron = re.compile(rf"(?<!\w){re.escape(tabla)}(?!\w)")
    return any(h.regla in REGLAS_NOLOCK and patron.search(h.mensaje) for h in verificar_procedimiento_normal(sql))


class NoSeSugiereEnLaTablaQueSeActualizaTest(unittest.TestCase):
    CASOS = {
        "lee el saldo y luego lo actualiza": (
            "SELECT @nSaldo = nSaldoDisp FROM dbo.Captaciones WHERE cCtaCod = @cCtaCod\n"
            "UPDATE dbo.Captaciones SET nSaldoDisp = nSaldoDisp - @nMonto WHERE cCtaCod = @cCtaCod", "Captaciones"),
        "UPDATE con alias (UPDATE A … FROM tabla A)": (
            "SELECT @nSaldoEmp = nSaldoEmpleador FROM CAPTACIONES.CuentaSueldo WHERE cCtaCod = @cCtaCod\n"
            "UPDATE A SET A.nSaldoEmpleador = @nSaldoEmp FROM CAPTACIONES.CuentaSueldo A WHERE A.cCtaCod = @cCtaCod",
            "CuentaSueldo"),
        "DELETE": (
            "SELECT @n = COUNT(1) FROM dbo.CaptaPlanDet WHERE cCtaCod = @cCtaCod\n"
            "DELETE FROM dbo.CaptaPlanDet WHERE cCtaCod = @cCtaCod", "CaptaPlanDet"),
        "MERGE": (
            "SELECT @n = COUNT(1) FROM dbo.SaldoDiario WHERE cCtaCod = @cCtaCod\n"
            "MERGE dbo.SaldoDiario AS d USING (SELECT @cCtaCod AS c) s ON d.cCtaCod = s.c "
            "WHEN MATCHED THEN UPDATE SET d.nSaldo = 0;", "SaldoDiario"),
        "lee con esquema y actualiza sin esquema y en mayúsculas": (
            "SELECT @nSaldo = nSaldo FROM dbo.Producto WHERE cCtaCod = @cCtaCod\n"
            "UPDATE PRODUCTO SET nSaldo = @nSaldo + 1 WHERE cCtaCod = @cCtaCod", "Producto"),
        "correlativo MAX + 1 de una tabla que se actualiza": (
            "SELECT @nDep = MAX(nNroDeposito) FROM dbo.CaptaPlan WHERE cCtaCod = @cCtaCod\n"
            "UPDATE dbo.CaptaPlan SET nIntAcum = 0 WHERE cCtaCod = @cCtaCod AND nNroDeposito = @nDep", "CaptaPlan"),
        "UPDATE TOP (1)": (
            "SELECT @n = nEstado FROM dbo.DocRec WHERE cNroDoc = @cDoc\n"
            "UPDATE TOP (1) dbo.DocRec SET nEstado = 2 WHERE cNroDoc = @cDoc", "DocRec"),
        "UPDATE a través de una subconsulta con alias (PA_NET_CCEExtArchivoRecep)": (
            "SELECT @cPersEmp = cPersEmp FROM CAPTACIONES.CAP_CTS_SUELDOS WHERE cPersCod = @cPersCod\n"
            "UPDATE Y SET Y.nMontoRem = X.nMontoRem\n"
            "FROM (SELECT nIdSueldo, nMontoRem FROM CAPTACIONES.CAP_CTS_SUELDOS_HISTORIAL WHERE nId = @nHist) X\n"
            "JOIN (SELECT nId, nMontoRem FROM CAPTACIONES.CAP_CTS_SUELDOS WHERE nId = @nSueldo) Y ON Y.nId = X.nIdSueldo",
            "CAPTACIONES.CAP_CTS_SUELDOS"),
        "la tabla se lee en el JOIN de otro UPDATE": (
            "UPDATE PF SET PF.dUltCierreAnt = C.dUltCierre FROM dbo.CaptacPlazoFijo PF "
            "INNER JOIN dbo.Captaciones C ON C.cCtaCod = PF.cCtaCod WHERE C.cCtaCod = @cCtaCod\n"
            "UPDATE dbo.Captaciones SET nSaldoDisp = 0 WHERE cCtaCod = @cCtaCod", "Captaciones"),
    }

    def test_no_se_sugiere(self):
        for caso, (sql, tabla) in self.CASOS.items():
            with self.subTest(caso=caso):
                self.assertFalse(_menciona(sql, tabla), sql)


class SeSigueSugiriendoTest(unittest.TestCase):
    def test_tabla_que_solo_recibe_insert(self):
        sql = ("SELECT @n = nMonto FROM dbo.MovCap WHERE nMovNro = @nMovNro\n"
               "INSERT INTO dbo.MovCap (nMovNro, nMonto) VALUES (@nNuevo, @n)")
        self.assertTrue(_menciona(sql, "MovCap"))

    def test_alias_repetido_en_otra_sentencia_no_confunde(self):
        sql = ("UPDATE A SET A.nSaldoDisp = 0 FROM dbo.Captaciones A WHERE A.cCtaCod = @cCtaCod\n"
               "SELECT @c = A.cAgeDescripcion FROM dbo.Agencias A WHERE A.cAgeCod = '01'")
        self.assertTrue(_menciona(sql, "Agencias"))
        self.assertFalse(_menciona(sql, "Captaciones"))

    def test_subconsulta_del_lado_que_no_se_actualiza_ya_no_se_marca(self):
        # Se actualiza Y con el monto que sale de X (el historial). Desde el 7 dic. (usuaria, UpdMantenimientoCta_SP)
        # las tablas que acompañan a un UPDATE/DELETE de una tabla física no llevan NOLOCK: deciden qué se graba.
        sql = ("UPDATE Y SET Y.nMontoRem = X.nMontoRem\n"
               "FROM (SELECT nIdSueldo, nMontoRem FROM CAPTACIONES.CAP_CTS_SUELDOS_HISTORIAL WHERE nId = @nHist) X\n"
               "JOIN (SELECT nId, nMontoRem FROM CAPTACIONES.CAP_CTS_SUELDOS WHERE nId = @nSueldo) Y ON Y.nId = X.nIdSueldo")
        self.assertFalse(_menciona(sql, "CAP_CTS_SUELDOS_HISTORIAL"))

    def test_tabla_solo_leida_junto_a_otras_actualizadas(self):
        sql = ("SELECT @n = nIdCampania FROM Captaciones.Campania WHERE nProducto = 233\n"
               "UPDATE dbo.Captaciones SET nTEA = 1 WHERE cCtaCod = @cCtaCod")
        self.assertTrue(_menciona(sql, "Campania"))

    def test_temporal_o_variable_con_el_mismo_nombre_no_cuenta(self):
        for objetivo in ("#Captaciones", "@Captaciones"):
            with self.subTest(objetivo=objetivo):
                sql = (f"SELECT @n = nSaldoDisp FROM dbo.Captaciones WHERE cCtaCod = @cCtaCod\n"
                       f"UPDATE {objetivo} SET nSaldoDisp = @n")
                self.assertTrue(_menciona(sql, "dbo.Captaciones"))


class ProductoSeEvaluaTest(unittest.TestCase):
    def test_producto_solo_leido_es_evaluar_bajo(self):
        hallazgos = [h for h in verificar_procedimiento_normal(
            "SELECT @n = nSaldo FROM dbo.Producto WHERE cCtaCod = @cCtaCod") if h.regla in REGLAS_NOLOCK]
        self.assertEqual([(h.regla, h.severidad.value) for h in hallazgos], [("NOLOCK_POR_EVALUAR", "bajo")])

    def test_constantes_siguen_siendo_agregar(self):
        hallazgos = [h for h in verificar_procedimiento_normal(
            "SELECT @n = nConsSisValor FROM dbo.ConstSistema WHERE nConsSisCod = 16") if h.regla in REGLAS_NOLOCK]
        self.assertEqual([h.regla for h in hallazgos], ["CONSULTA_SIN_NOLOCK"])


class ReportesNoCambiaTest(unittest.TestCase):
    def test_en_reportes_se_sigue_pidiendo_nolock_aunque_se_actualice(self):
        sql = ("ALTER PROCEDURE dbo.PA_GDD_X_Sel AS\nBEGIN\n"
               " SELECT nSaldoDisp FROM dbo.Captaciones WHERE cCtaCod = '1'\n"
               " UPDATE dbo.Captaciones SET nSaldoDisp = 0 WHERE cCtaCod = '1'\nEND")
        self.assertTrue(any("Captaciones" in h.mensaje and "NOLOCK" in h.mensaje for h in verificar_reporte(sql)))
