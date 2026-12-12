"""Base..Tabla (esquema omitido) se lee como una sola tabla en todas las reglas (usuaria, 11 dic., PRB11
PA_CreaAnexo05: «DBCMACICACONSOL..FondoCreditoConsol WITH(NOLOCK)» salía como la tabla «DBCMACICACONSOL» sin
NOLOCK). Y la misma tabla escrita con otras mayúsculas es un solo caso (SQL Server no distingue mayúsculas)."""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_reportes import verificar_reporte
from app.analizadores.analizador_scripts import verificar_script

ENCABEZADO = """/*
PROCEDIMIENTO : dbo.PA_Credito_Sel_Saldos
PROPOSITO     : Procedimiento que lista los saldos.
AUTOR         : ABCD
FECHA         : 2026-12-11
FECHA       USUARIO     DESCRIPCION
2026-12-11  ABCD        Creación.
EXEC dbo.PA_Credito_Sel_Saldos '2026-11-30'
*/
"""

CON_NOLOCK = ENCABEZADO + """CREATE PROCEDURE dbo.PA_Credito_Sel_Saldos
    @dFecha DATE
AS
BEGIN
    SET NOCOUNT ON
    CREATE TABLE #Saldo (cCtaCod VARCHAR(18) COLLATE SQL_Latin1_General_CP1_CI_AS)
    INSERT INTO #Saldo (cCtaCod)
    SELECT A.cCtaCod
    FROM DBCMACICACONSOL..FondoCreditoConsol A WITH(NOLOCK)
    INNER JOIN dbCmacicaConsol . . CreditoConsol B WITH (NOLOCK) ON B.cCtaCod = A.cCtaCod
    LEFT JOIN [DBCMACICACONSOL]..[CreditoHonradoConsol] C WITH (NOLOCK) ON C.cCtaCod = A.cCtaCod
    WHERE A.dFecha = @dFecha
      AND NOT EXISTS (SELECT 1 FROM dbcmacicaconsol..ColocCalifProvTotal D WITH (NOLOCK) WHERE D.cCtaCod = A.cCtaCod)
    SELECT S.cCtaCod FROM #Saldo S
    DROP TABLE IF EXISTS #Saldo
END
"""


def _textos(hallazgos):
    return [(h.regla, h.mensaje) for h in hallazgos]


class BaseDosPuntosTabla(unittest.TestCase):
    def test_con_nolock_no_se_toma_la_base_como_tabla(self):
        for nombre, revisar in (("Procedimientos", verificar_procedimiento_normal), ("Reportes", verificar_reporte)):
            with self.subTest(nombre):
                for regla, mensaje in _textos(revisar(CON_NOLOCK)):
                    self.assertNotIn("NOLOCK", regla, mensaje)
                    self.assertNotRegex(mensaje, r"(?i)\bDBCMACICACONSOL\b(?!\s*\.)", mensaje)

    def test_sin_nolock_nombra_la_tabla_completa(self):
        sin = CON_NOLOCK.replace(" WITH(NOLOCK)", "").replace(" WITH (NOLOCK)", "")
        for nombre, revisar, regla in (("Procedimientos", verificar_procedimiento_normal, "NOLOCK_POR_EVALUAR"),
                                       ("Reportes", verificar_reporte, "TABLA_FISICA_SIN_NOLOCK")):
            with self.subTest(nombre):
                [hallazgo] = [h for h in revisar(sin) if h.regla == regla]
                for tabla in ("FondoCreditoConsol", "CreditoConsol", "CreditoHonradoConsol", "ColocCalifProvTotal"):
                    self.assertIn(tabla, hallazgo.mensaje)
                self.assertNotRegex(hallazgo.mensaje, r"(?i)\bDBCMACICACONSOL\b(?!\s*\.)")

    def test_esquema_omitido_misma_tabla_con_otras_mayusculas_es_un_caso(self):
        texto = CON_NOLOCK.replace("FROM dbcmacicaconsol..ColocCalifProvTotal D",
                                   "FROM dbcmacicaconsol..FondoCreditoConsol D")
        for revisar in (verificar_procedimiento_normal, verificar_reporte):
            with self.subTest(revisar.__name__):
                [hallazgo] = [h for h in revisar(texto) if h.regla == "ESQUEMA_OMITIDO_ENTRE_BASES"]
                self.assertEqual(hallazgo.mensaje.lower().count("..fondocreditoconsol"), 1, hallazgo.mensaje)
                self.assertIn("DBCMACICACONSOL..FondoCreditoConsol", hallazgo.mensaje)

    def test_script_de_datos(self):
        script = ("BEGIN TRY\nBEGIN TRANSACTION\nUPDATE DBCMACICACONSOL..CreditoConsol SET nEstado = 1 "
                  "WHERE cCtaCod = '109012021000123456'\nCOMMIT TRANSACTION\nEND TRY\nBEGIN CATCH\n"
                  "IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION\nEND CATCH\n")
        for regla, mensaje in _textos(verificar_script(script)):
            self.assertNotRegex(mensaje, r"(?i)\bDBCMACICACONSOL\b(?!\s*\.)", mensaje)



class OperacionSinRepetir(unittest.TestCase):
    def test_insert_e_insert_into_son_la_misma_operacion(self):
        texto = ENCABEZADO.replace("PA_Credito_Sel_Saldos", "PA_Credito_Ins_Saldos") + """CREATE PROCEDURE dbo.PA_Credito_Ins_Saldos
AS
BEGIN
    INSERT INTO MOVCAP (nMovNro) VALUES (1)
    INSERT MovCap (nMovNro) VALUES (2)
    DELETE FROM dbo.Lote WHERE nLote = 1
    DELETE dbo.LOTE WHERE nLote = 2
END
"""
        [hallazgo] = [h for h in verificar_reporte(texto) if h.regla == "MODIFICACION_TABLA_FISICA"]
        self.assertIn("MOVCAP (INSERT INTO)", hallazgo.mensaje)
        self.assertIn("dbo.Lote (DELETE FROM)", hallazgo.mensaje)
        self.assertNotIn("INSERT INTO, INSERT", hallazgo.mensaje)
        self.assertNotIn("MovCap", hallazgo.mensaje)



class MismaTablaConYSinEsquema(unittest.TestCase):
    """PRB11 PA_CreaAnexo05Det2: «dbo.ColocCalifProv» y «ColocCalifProv» salían como dos tablas sin NOLOCK."""

    TEXTO = ENCABEZADO + """CREATE PROCEDURE dbo.PA_Credito_Sel_Saldos
    @dFecha DATE
AS
BEGIN
    SELECT ca.cCalGen FROM dbo.ColocCalifProv ca
    WHERE NOT EXISTS (SELECT cPersCod FROM ColocCalifProv WHERE cPersCod = ca.cPersCod)
      AND NOT EXISTS (SELECT 1 FROM [DBO].[COLOCCALIFPROV] X WHERE X.cPersCod = ca.cPersCod)
END
"""

    def test_una_sola_vez_con_su_esquema(self):
        for revisar, regla in ((verificar_procedimiento_normal, "NOLOCK_POR_EVALUAR"),
                               (verificar_reporte, "TABLA_FISICA_SIN_NOLOCK")):
            with self.subTest(regla):
                [hallazgo] = [h for h in revisar(self.TEXTO) if h.regla == regla]
                self.assertEqual(hallazgo.mensaje.split(" Se recomienda")[0].lower().count("coloccalifprov"), 1, hallazgo.mensaje)
                self.assertIn("dbo.ColocCalifProv", hallazgo.mensaje)

    def test_tablas_de_otro_esquema_no_se_juntan(self):
        from app.analizadores.nombre_de_tabla import tablas_unicas
        self.assertEqual(tablas_unicas(["dbo.Cuenta", "Cuenta", "Captaciones.Cuenta", "[CAPTACIONES].[CUENTA]",
                                        "Base..Cuenta", "Base.dbo.Cuenta", "Otra..Cuenta"]),
                         ["dbo.Cuenta", "Captaciones.Cuenta", "Base..Cuenta", "Otra..Cuenta"])


if __name__ == "__main__":
    unittest.main()
