"""CODIGO_SQL_COMENTADO: un bloque /* */ que empieza con IF o SET @x = también es código (usuaria, 8 dic.).

Caso real PRB05 Conciliacion.PA_RegistrosSeguros_Sel L158: «/*IF (@nSaldoCuentaContable = 0) BEGIN SET … END */».
Solo en Procedimientos (Reportes no se toca sin preguntar).
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_reportes import verificar_reporte

REGLA = "CODIGO_SQL_COMENTADO"


def _pa(comentario):
    return ("ALTER PROCEDURE dbo.PA_X_Sel @n INT AS\nBEGIN\n SET NOCOUNT ON\n"
            f" {comentario}\n SELECT nId FROM dbo.T WITH (NOLOCK) WHERE nId = @n\nEND")


def _marca(sql):
    return any(h.regla == REGLA for h in verificar_procedimiento_normal(sql))


class BloqueConIfTest(unittest.TestCase):
    def test_caso_real(self):
        self.assertTrue(_marca(_pa("/*IF (@nSaldo = 0)\n BEGIN\n  SET @nSaldo = ISNULL((select n FROM CtaSaldo), 0)\n END\n */")))

    def test_if_exists(self):
        self.assertTrue(_marca(_pa("/* IF EXISTS (SELECT 1 FROM dbo.T) RETURN */")))

    def test_if_con_variable(self):
        self.assertTrue(_marca(_pa("/* IF @bReproceso = 1 BEGIN RETURN END */")))

    def test_bloque_de_variables_de_prueba_sigue_sin_marcarse(self):
        # Regla anterior: un bloque solo con «SET @x = valor» son variables de prueba.
        self.assertFalse(_marca(_pa("/* SET @nMonto = 0 */")))

    def test_descripciones_no_se_marcan(self):
        for comentario in ("/* SI EXISTE EL SALDO SE ACTUALIZA */", "/* IF ES REPROCESO SE ACTUALIZA */",
                           "/* SETEO DE VARIABLES */", "/* Set de datos de prueba */", "/* INFORMACION GENERAL */"):
            with self.subTest(comentario):
                self.assertFalse(_marca(_pa(comentario)))

    def test_reportes_no_cambia(self):
        sql = ("ALTER PROCEDURE dbo.PA_GDD_X_Sel @n INT AS\nBEGIN\n SET NOCOUNT ON\n"
               " /*IF (@n = 0) BEGIN SET @n = 1 END*/\n SELECT nId FROM dbo.T WITH (NOLOCK) WHERE nId = @n\nEND")
        self.assertFalse(any(h.regla == REGLA for h in verificar_reporte(sql)))


if __name__ == "__main__":
    unittest.main()
