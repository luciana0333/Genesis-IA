"""ALTER sin diccionario: el procedimiento ya existe y puede estar documentado, así que se pide VALIDAR, no documentar
(usuaria, 9 dic., PRB09 PA_SelColocPignoraticioDatosCredito). En tablas no cambia: un ADD es una columna nueva y sí
debe documentarse (COLUMNA_FALTANTE).
"""

import unittest

from app.analizadores.analizador_diccionario_procedimientos import verificar_diccionario
from app.analizadores.analizador_diccionario_tablas import verificar_diccionario_tablas

DD_DE_C = ("EXEC sys.sp_addextendedproperty @name=N'MS_Description', @value=N'Procedimiento que consulta.', "
           "@level0type=N'SCHEMA', @level0name=N'dbo', @level1type=N'PROCEDURE', @level1name=N'PA_C_Sel_X'")


def alter_sin_diccionario(hallazgos):
    return [h for h in hallazgos if h.regla == "ALTER_SIN_DICCIONARIO"]


class TestAlterSinDiccionario(unittest.TestCase):
    def test_procedimiento_pide_validar(self):
        [hallazgo] = alter_sin_diccionario(verificar_diccionario("ALTER PROCEDURE dbo.PA_A_Sel_X (@a INT)", ""))
        self.assertEqual(
            hallazgo.mensaje,
            "Se observa que el procedimiento dbo.PA_A_Sel_X se modifica (ALTER PROCEDURE) y no se adjuntó su "
            "diccionario. Se recomienda validar que el procedimiento y sus parámetros se encuentren documentados y, "
            "si se agrega algún parámetro nuevo, añadirlo al diccionario, ya que al ser un procedimiento existente "
            "puede que ya cuente con su documentación.")
        self.assertEqual(hallazgo.severidad.value, "bajo")

    def test_funcion_pide_validar(self):
        [hallazgo] = alter_sin_diccionario(
            verificar_diccionario("ALTER FUNCTION dbo.FN_X (@a INT) RETURNS INT", "", "funcion"))
        self.assertIn("Se observa que la función dbo.FN_X se modifica (ALTER FUNCTION)", hallazgo.mensaje)
        self.assertIn("validar que la función y sus parámetros", hallazgo.mensaje)
        self.assertIn("al ser una función existente", hallazgo.mensaje)

    def test_varios_alter_en_una_observacion(self):
        """Lote 001: 35 ALTER sin diccionario → una sola observación con la lista y la recomendación una vez."""
        firmas = ("ALTER PROCEDURE dbo.PA_A_Sel_X (@a INT)\n\nALTER PROCEDURE dbo.PA_B_Sel_X (@b INT)\n\n"
                  "ALTER PROCEDURE dbo.PA_C_Sel_X (@c INT)")
        [hallazgo] = alter_sin_diccionario(verificar_diccionario(firmas, DD_DE_C))
        self.assertEqual(
            hallazgo.mensaje,
            "Se identificaron 2 procedimientos que se modifican (ALTER PROCEDURE) sin su diccionario: "
            "dbo.PA_A_Sel_X; dbo.PA_B_Sel_X. Se recomienda validar que cada procedimiento y sus parámetros se "
            "encuentren documentados y, si se agrega algún parámetro nuevo, añadirlo al diccionario, ya que al ser "
            "procedimientos existentes puede que ya cuenten con su documentación.")

    def test_create_sigue_pidiendo_documentar(self):
        firmas = "CREATE PROCEDURE dbo.PA_A_Sel_X (@a INT)\n\nCREATE PROCEDURE dbo.PA_C_Sel_X"
        reglas = {h.regla for h in verificar_diccionario(firmas, DD_DE_C)}
        self.assertNotIn("ALTER_SIN_DICCIONARIO", reglas)
        self.assertIn("PROCEDIMIENTO_SIN_DESCRIPCION", reglas)


class TestTablasNoCambian(unittest.TestCase):
    def test_add_column_exige_documentar(self):
        reglas = {h.regla: h.severidad.value for h in
                  verificar_diccionario_tablas("ALTER TABLE dbo.Cliente ADD cCorreo VARCHAR(50) NULL;", "")}
        self.assertEqual(reglas, {"COLUMNA_FALTANTE": "alto"})

    def test_alter_column_pide_validar(self):
        reglas = {h.regla for h in
                  verificar_diccionario_tablas("ALTER TABLE dbo.Cliente ALTER COLUMN cNombre VARCHAR(200) NULL;", "")}
        self.assertEqual(reglas, {"VALIDAR_COLUMNA_MODIFICADA"})

    def test_solo_restricciones_o_drop_no_observa(self):
        for sql in ("ALTER TABLE dbo.Cliente ADD CONSTRAINT DF_Cliente_nEstado DEFAULT 1 FOR nEstado;",
                    "ALTER TABLE dbo.Cliente DROP COLUMN cViejo;"):
            with self.subTest(sql=sql):
                self.assertEqual(verificar_diccionario_tablas(sql, ""), [])


if __name__ == "__main__":
    unittest.main()
