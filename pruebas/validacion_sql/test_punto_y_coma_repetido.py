import unittest

from app.analizadores.analizador_indices import verificar_indices
from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_reportes import verificar_reporte
from app.analizadores.analizador_tablas import verificar_tabla

REGLA = "PUNTO_Y_COMA_REPETIDO"


def _del_punto_y_coma(hallazgos):
    return [h for h in hallazgos if h.regla == REGLA]


class TestPuntoYComaRepetido(unittest.TestCase):
    """«;;» es baja en Tablas (tabla e índices) y Procedimientos (usuaria, 29 nov.). No es del validador."""

    def test_tabla(self):
        tabla = "CREATE TABLE dbo.Producto (\n    nProductoId INT NOT NULL\n);;"
        encontrados = _del_punto_y_coma(verificar_tabla(tabla, False))
        self.assertEqual([(h.severidad.value, h.linea) for h in encontrados], [("bajo", 3)])
        self.assertIn("Se identificó el uso de dos puntos y coma consecutivos (;;) en la línea 3", encontrados[0].mensaje)
        self.assertEqual(_del_punto_y_coma(verificar_tabla("CREATE TABLE dbo.Producto (nProductoId INT);", False)), [])

    def test_indices_con_sus_lineas(self):
        indices = "CREATE NONCLUSTERED INDEX IXN_Producto_cNombre\n    ON dbo.Producto (cNombre);;"
        encontrados = _del_punto_y_coma(verificar_indices(indices, ""))
        self.assertEqual([(h.linea, getattr(h, "seccion", None)) for h in encontrados], [(2, "indices")])

    def test_procedimiento(self):
        sql = "CREATE PROCEDURE dbo.PA_Producto_Sel_Todo\nAS\nBEGIN\n    SELECT 1;;\n    SELECT 2;\n    SELECT 3; ;\nEND"
        encontrados = _del_punto_y_coma(verificar_procedimiento_normal(sql))
        self.assertEqual(len(encontrados), 1)
        self.assertEqual(encontrados[0].lineas, [4, 6])
        self.assertEqual(encontrados[0].severidad.value, "bajo")

    def test_textos_y_comentarios_no_cuentan(self):
        sql = "CREATE PROCEDURE dbo.PA_X_Sel_Y\nAS\nBEGIN\n    -- fin;;\n    SELECT ';;' AS c;\nEND"
        self.assertEqual(_del_punto_y_coma(verificar_procedimiento_normal(sql)), [])

    def test_punto_y_coma_antes_de_with_o_throw_no_cuenta(self):
        """Caso real del historial: «…nCargoConfianza;\\n\\n;WITH Quincena AS (» es la costumbre correcta."""
        sql = ("CREATE PROCEDURE dbo.PA_X_Sel_Y\nAS\nBEGIN\n    SELECT a FROM #T;\n\n;WITH Q AS (SELECT 1 AS a)\n"
               "    SELECT a FROM Q;\n    BEGIN TRY SELECT 1; END TRY\n    BEGIN CATCH\n        ROLLBACK;\n        ;THROW;\n"
               "    END CATCH\nEND")
        self.assertEqual(_del_punto_y_coma(verificar_procedimiento_normal(sql)), [])
        # Pero un «;;» de tipeo en el mismo script sí se marca.
        self.assertEqual(len(_del_punto_y_coma(verificar_procedimiento_normal(sql.replace("FROM Q;", "FROM Q;;")))), 1)

    def test_reportes_no_cambian(self):
        """Solo Tablas y Procedimientos: Reportes queda como estaba (no se mezclan los módulos)."""
        sql = "CREATE PROCEDURE dbo.PA_GDD_X_Sel_Y\nAS\nBEGIN\n    SELECT 1;;\nEND"
        self.assertEqual(_del_punto_y_coma(verificar_reporte(sql)), [])


if __name__ == "__main__":
    unittest.main()
