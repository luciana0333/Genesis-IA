"""Bitbucket: el diccionario del PR se revisa con la firma de cada procedimiento (usuaria, 9 dic.).

Ella pega en Diccionarios solo el CREATE/ALTER con el nombre y los parámetros, hasta antes del AS, de todos los
procedimientos del cambio juntos. Bitbucket hace lo mismo: el clasificador corta la firma y la pantalla las junta.
"""

import unittest

from app.analizadores.analizador_diccionario_procedimientos import (
    extraer_esquema_y_nombre, extraer_parametros, extraer_tipo_sentencia, verificar_diccionario,
)
from app.bitbucket.clasificador import clasificar, crea_procedimiento_nuevo, firma


class TestFirma(unittest.TestCase):
    def test_corta_hasta_antes_del_as_del_cuerpo(self):
        casos = {
            # AS dentro de comentarios, textos y alias del cuerpo no cuentan.
            "CREATE PROCEDURE dbo.PA_X_Sel_A\n(\n  @a INT = 0, -- uno AS dos\n  @b VARCHAR(10) = 'AS'\n)\nAS\nBEGIN SELECT 1 AS x END":
                "CREATE PROCEDURE dbo.PA_X_Sel_A\n(\n  @a INT = 0, -- uno AS dos\n  @b VARCHAR(10) = 'AS'\n)",
            # @p AS INT es el tipo del parámetro, no el cuerpo.
            "ALTER PROC dbo.PA_X_Sel_A @a AS INT, @b AS VARCHAR(5) OUTPUT\nAS SELECT 1":
                "ALTER PROC dbo.PA_X_Sel_A @a AS INT, @b AS VARCHAR(5) OUTPUT",
            "CREATE PROCEDURE dbo.PA_X_Sel_A @a INT WITH EXECUTE AS OWNER, RECOMPILE AS SELECT 1":
                "CREATE PROCEDURE dbo.PA_X_Sel_A @a INT WITH EXECUTE AS OWNER, RECOMPILE",
            "/* AS */ CREATE PROCEDURE [dbo].[PA_X_Sel_A] AS SELECT 1": "CREATE PROCEDURE [dbo].[PA_X_Sel_A]",
            "create procedure dbo.PA_X_Sel_A(@a int)as select 1": "create procedure dbo.PA_X_Sel_A(@a int)",
            "CREATE OR ALTER PROCEDURE dbo.A (@a INT) AS SELECT 1": "CREATE OR ALTER PROCEDURE dbo.A (@a INT)",
            "CREATE FUNCTION dbo.FN_X(@a INT) RETURNS @t TABLE (c INT) AS BEGIN RETURN END":
                "CREATE FUNCTION dbo.FN_X(@a INT) RETURNS @t TABLE (c INT)",
            # Un ALTER PROCEDURE dentro de un texto (SQL dinámico) no es otra firma.
            "CREATE PROC dbo.A @a INT AS EXEC('ALTER PROCEDURE dbo.Z AS SELECT 1')": "CREATE PROC dbo.A @a INT",
            # Ya viene solo la firma: queda igual.
            "CREATE PROCEDURE dbo.PA_X (@a INT)": "CREATE PROCEDURE dbo.PA_X (@a INT)",
        }
        for sql, esperado in casos.items():
            with self.subTest(sql=sql[:40]):
                self.assertEqual(firma(sql), esperado)

    def test_varios_en_un_archivo_van_todos(self):
        self.assertEqual(firma("CREATE PROC dbo.A @a INT AS SELECT 1\nGO\nCREATE PROC dbo.B @b INT AS SELECT 2"),
                         "CREATE PROC dbo.A @a INT\n\nCREATE PROC dbo.B @b INT")

    def test_conserva_nombre_tipo_y_parametros(self):
        sql = """USE DBCMACICA
GO
/*********************************************
 Creado por: XX el 07/08/2014  AS de prueba
**********************************************/
ALTER PROCEDURE COLOCACIONES.PA_Credito_Sel_Datos
(
    @cCtaCod VARCHAR(18),
    @nTipo   INT = 0 OUTPUT
)
AS
BEGIN
    DECLARE @nOtro INT
    SELECT @nOtro = 1
END"""
        corto = firma(sql)
        self.assertTrue(corto.startswith("ALTER PROCEDURE COLOCACIONES.PA_Credito_Sel_Datos"))
        self.assertNotIn("BEGIN", corto)
        for extraer in (extraer_tipo_sentencia, extraer_esquema_y_nombre, extraer_parametros):
            self.assertEqual(extraer(corto), extraer(sql))


class TestClasificadorConFirma(unittest.TestCase):
    def test_procedimientos_reportes_y_funciones_traen_firma(self):
        archivos = clasificar([
            {"id": "1", "ruta": "a.sql", "estado": "agregado", "contenido": "CREATE PROCEDURE dbo.PA_A_Ins_X (@a INT) AS SELECT 1"},
            {"id": "2", "ruta": "b.sql", "estado": "agregado", "contenido": "CREATE PROCEDURE dbo.PA_GDD_B_Sel_X (@b INT) AS SELECT 1"},
            {"id": "3", "ruta": "c.sql", "estado": "agregado", "contenido": "CREATE FUNCTION dbo.FN_C (@c INT) RETURNS INT AS BEGIN RETURN 1 END"},
            {"id": "4", "ruta": "d.sql", "estado": "agregado", "contenido": "CREATE TABLE dbo.Tabla (nId INT)"},
        ])
        por_id = {a["id"]: a for a in archivos}
        self.assertEqual(por_id["1"]["firma"], "CREATE PROCEDURE dbo.PA_A_Ins_X (@a INT)")
        self.assertEqual(por_id["2"]["firma"], "CREATE PROCEDURE dbo.PA_GDD_B_Sel_X (@b INT)")
        self.assertEqual(por_id["3"]["firma"], "CREATE FUNCTION dbo.FN_C (@c INT) RETURNS INT")
        self.assertNotIn("firma", por_id["4"])


class TestCreaProcedimientoNuevo(unittest.TestCase):
    """Usuaria, 9 dic.: si el PR no trae diccionario, solo se observan los CREATE que de verdad son nuevos."""

    def test_create_sin_encabezado_o_reciente_es_nuevo(self):
        self.assertTrue(crea_procedimiento_nuevo("CREATE PROCEDURE dbo.PA_A_Ins_X (@a INT) AS SELECT 1"))
        self.assertTrue(crea_procedimiento_nuevo("CREATE OR ALTER PROCEDURE dbo.PA_A_Ins_X AS SELECT 1"))

    def test_alter_no_es_nuevo(self):
        self.assertFalse(crea_procedimiento_nuevo("ALTER PROCEDURE dbo.PA_A_Ins_X (@a INT) AS SELECT 1"))
        # El CREATE dentro de un comentario o texto no cuenta.
        self.assertFalse(crea_procedimiento_nuevo("/* CREATE PROCEDURE dbo.X */ ALTER PROCEDURE dbo.PA_A_Ins_X AS SELECT 1"))

    def test_create_de_uno_que_ya_existe_no_es_nuevo(self):
        """PRB09 FluCredAprb_InsDatos_SP: CREATE, pero creado el 22/02/2016 y con cambios después."""
        sql = """/*
 Fecha de creación : 22/02/2016
 Modificado        : 15/05/2019 - se agrega validación
 Modificado        : 23/11/2026 - nuevo campo
*/
CREATE PROCEDURE COLOCACIONES.FluCredAprb_InsDatos_SP (@xData XML) AS SELECT 1"""
        self.assertFalse(crea_procedimiento_nuevo(sql))

    def test_clasificador_lo_indica(self):
        [archivo] = clasificar([{"id": "1", "ruta": "a.sql", "estado": "agregado",
                                 "contenido": "CREATE PROCEDURE dbo.PA_A_Ins_X (@a INT) AS SELECT 1"}])
        self.assertTrue(archivo["creaNuevo"])


class TestDiccionarioConVariosProcedimientos(unittest.TestCase):
    """Caso PRB09: un DD_PA con 2 PA documentados y 4 PA en el PR (2 sin documentar)."""

    DD = """EXEC sys.sp_addextendedproperty @name=N'MS_Description', @value=N'Procedimiento que registra el riesgo cambiario.', @level0type=N'SCHEMA', @level0name=N'COLOCACIONES', @level1type=N'PROCEDURE', @level1name=N'PA_Riesgo_Ins'
GO
EXEC sys.sp_addextendedproperty @name=N'MS_Description', @value=N'Código de cuenta.', @level0type=N'SCHEMA', @level0name=N'COLOCACIONES', @level1type=N'PROCEDURE', @level1name=N'PA_Riesgo_Ins', @level2type=N'PARAMETER', @level2name=N'@cCtaCod'
GO
EXEC sys.sp_addextendedproperty @name=N'MS_Description', @value=N'Procedimiento que consulta el riesgo cambiario.', @level0type=N'SCHEMA', @level0name=N'COLOCACIONES', @level1type=N'PROCEDURE', @level1name=N'PA_Riesgo_Sel'
GO
EXEC sys.sp_addextendedproperty @name=N'MS_Description', @value=N'Código de cuenta.', @level0type=N'SCHEMA', @level0name=N'COLOCACIONES', @level1type=N'PROCEDURE', @level1name=N'PA_Riesgo_Sel', @level2type=N'PARAMETER', @level2name=N'@cCtaCod'
GO"""
    PAS = {
        "PA_Riesgo_Ins": "CREATE PROCEDURE COLOCACIONES.PA_Riesgo_Ins\n(\n    @cCtaCod VARCHAR(18)\n)\nAS\nBEGIN\n    SET NOCOUNT ON\nEND",
        "PA_Riesgo_Sel": "CREATE PROCEDURE COLOCACIONES.PA_Riesgo_Sel\n(\n    @cCtaCod VARCHAR(18)\n)\nAS\nBEGIN\n    SELECT 1\nEND",
        "PA_Credito_Sel": "ALTER PROCEDURE COLOCACIONES.PA_Credito_Sel\n(\n    @cCtaCod VARCHAR(18)\n)\nAS\nSELECT 1",
        "PA_Flujo_Ins": "CREATE PROCEDURE COLOCACIONES.PA_Flujo_Ins\n(\n    @xData XML\n)\nAS\nSELECT 1",
    }

    def test_todas_las_firmas_juntas_solo_dan_lo_que_falta(self):
        firmas = "\n\n".join(firma(sql) for sql in self.PAS.values())
        hallazgos = verificar_diccionario(firmas, self.DD, "procedimiento")
        reglas = sorted(h.regla for h in hallazgos)
        self.assertEqual(reglas, ["ALTER_SIN_DICCIONARIO", "PARAMETRO_FALTANTE", "PROCEDIMIENTO_SIN_DESCRIPCION"])
        texto = " ".join(h.mensaje for h in hallazgos)
        self.assertIn("PA_Credito_Sel", texto)
        self.assertIn("PA_Flujo_Ins", texto)
        self.assertNotIn("PA_Riesgo", texto)


if __name__ == "__main__":
    unittest.main()
