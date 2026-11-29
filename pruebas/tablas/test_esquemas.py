import unittest

from app.analizadores.analizador_esquemas import tiene_esquema, verificar_esquema
from app.analizadores.analizador_tablas import verificar_tabla


def _reglas(sql):
    return sorted(h.regla for h in verificar_esquema(sql))


class TestEsquemas(unittest.TestCase):
    """Reglas de esquema de la usuaria (29 nov.): metadatos, SQL dinámico y transacción completa. Nada más."""

    def test_esquema_sencillo_no_tiene_observaciones(self):
        for sql in ("CREATE SCHEMA PRODUCTOS;\nGO", "CREATE SCHEMA PRODUCTOS;", "create schema [Tablon]\nGO\n"):
            with self.subTest(sql=sql):
                self.assertTrue(tiene_esquema(sql))
                self.assertEqual(_reglas(sql), [])
                self.assertEqual(verificar_tabla(sql, False), [])

    def test_transaccion_completa_no_se_observa(self):
        sql = ("BEGIN TRY\n BEGIN TRANSACTION\n EXEC('CREATE SCHEMA PRODUCTOS')\n COMMIT TRANSACTION\nEND TRY\n"
               "BEGIN CATCH\n ROLLBACK TRANSACTION\nEND CATCH")
        self.assertNotIn("ESQUEMA_TRANSACCION_INCOMPLETA", _reglas(sql))

    def test_transaccion_sin_rollback_o_sin_commit(self):
        sin_rollback = verificar_esquema("BEGIN TRAN\nCREATE SCHEMA PRODUCTOS;\nCOMMIT")
        self.assertEqual([h.regla for h in sin_rollback], ["ESQUEMA_TRANSACCION_INCOMPLETA"])
        self.assertIn("sin ROLLBACK", sin_rollback[0].mensaje)
        sin_nada = verificar_esquema("BEGIN TRANSACTION\nCREATE SCHEMA PRODUCTOS;")
        self.assertIn("sin COMMIT ni ROLLBACK", sin_nada[0].mensaje)
        self.assertEqual(sin_nada[0].linea, 1)

    def test_metadatos_del_sistema(self):
        for sql in ("IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'PRODUCTOS')\nCREATE SCHEMA PRODUCTOS;",
                    "IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME = 'P')\n"
                    "EXEC('CREATE SCHEMA P')"):
            with self.subTest(sql=sql[:40]):
                self.assertIn("ESQUEMA_METADATOS_SISTEMA", _reglas(sql))

    def test_sql_dinamico(self):
        for sql in ("EXEC('CREATE SCHEMA PRODUCTOS')", "EXEC sp_executesql N'CREATE SCHEMA PRODUCTOS'",
                    "DECLARE @s NVARCHAR(100) = N'CREATE SCHEMA PRODUCTOS'\nEXEC(@s)"):
            with self.subTest(sql=sql):
                self.assertIn("ESQUEMA_SQL_DINAMICO", _reglas(sql))

    def test_lo_comentado_no_cuenta(self):
        sql = "-- IF EXISTS (SELECT 1 FROM sys.schemas)\n/* BEGIN TRAN */\nCREATE SCHEMA PRODUCTOS;"
        self.assertEqual(_reglas(sql), [])

    def test_punto_y_coma_repetido_es_baja(self):
        """SQL Server lo acepta (la usuaria lo probó en SQLEXPRESS, 29 nov.), pero ensucia el código."""
        hallazgos = verificar_esquema("CREATE SCHEMA Producto;;\nGO")
        self.assertEqual([(h.regla, h.severidad.value, h.linea) for h in hallazgos],
                         [("PUNTO_Y_COMA_REPETIDO", "bajo", 1)])
        varios = verificar_esquema("CREATE SCHEMA A; ;\nGO\nCREATE SCHEMA B;;;")
        self.assertEqual(varios[0].lineas, [1, 3])
        self.assertIn("las líneas 1, 3", varios[0].mensaje)

    def test_punto_y_coma_dentro_de_texto_o_comentario_no_cuenta(self):
        self.assertEqual(_reglas("-- fin;;\nCREATE SCHEMA Producto;"), [])
        self.assertNotIn("PUNTO_Y_COMA_REPETIDO", _reglas("EXEC('CREATE SCHEMA Producto;;')"))

    def test_falsos_positivos_de_la_revision_a_fondo(self):
        """29 nov.: la descripción del esquema y lo que es de la tabla (en el mismo script) no son del esquema."""
        descripcion = ("CREATE SCHEMA Producto;\nGO\nEXEC sys.sp_addextendedproperty @name=N'MS_Description', "
                       "@value=N'Productos', @level0type=N'SCHEMA', @level0name=N'Producto';")
        self.assertEqual(_reglas(descripcion), [])
        con_tabla = ("CREATE SCHEMA Producto;\r\nGO\r\nBEGIN TRAN\r\nIF NOT EXISTS (SELECT 1 FROM sys.tables WHERE "
                     "name='Item')\r\n  CREATE TABLE Producto.Item (nItemId INT);\r\nCOMMIT")
        self.assertEqual(verificar_esquema(con_tabla, solo_lotes_del_esquema=True), [])
        # El lote del esquema sí se revisa, aunque venga con la tabla.
        propio = "IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name='P')\r\n EXEC('CREATE SCHEMA P');\r\nGO\r\nCREATE TABLE P.T (a INT);"
        self.assertEqual(sorted(h.regla for h in verificar_esquema(propio, solo_lotes_del_esquema=True)),
                         ["ESQUEMA_METADATOS_SISTEMA", "ESQUEMA_SQL_DINAMICO"])

    def test_commit_dentro_de_un_texto_no_cierra_la_transaccion(self):
        self.assertIn("ESQUEMA_TRANSACCION_INCOMPLETA", _reglas("BEGIN TRAN\nCREATE SCHEMA P;\nPRINT 'COMMIT'\nROLLBACK"))

    def test_una_tabla_no_es_esquema(self):
        self.assertFalse(tiene_esquema("CREATE TABLE dbo.Producto (nProductoId INT)"))
        self.assertFalse(tiene_esquema("-- CREATE SCHEMA X\nCREATE TABLE dbo.Producto (nProductoId INT)"))


if __name__ == "__main__":
    unittest.main()
