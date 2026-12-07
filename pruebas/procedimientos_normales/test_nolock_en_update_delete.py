"""
NOLOCK en las tablas que acompañan a un UPDATE o DELETE (usuaria, 7 dic., CAPTACIONES.UpdMantenimientoCta_SP):
«UPDATE B SET B.NPLAZO = @nPlazo FROM dbo.CaptaCPFProgresivo A INNER JOIN dbo.CaptaPlan B …». Esas tablas deciden qué
filas y con qué valores se modifican: con NOLOCK se podría modificar según datos sin confirmar. Solo Procedimientos
(los reportes solo leen). Si lo que se modifica es una temporal o una variable de tabla, sigue siendo una lectura.
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_reportes import verificar_reporte

REGLAS = {"NOLOCK_POR_EVALUAR", "CONSULTA_SIN_NOLOCK"}


def _pa(cuerpo):
    return f"ALTER PROCEDURE dbo.P @c VARCHAR(18) AS\nBEGIN\nSET NOCOUNT ON\n{cuerpo}\nEND"


def _tablas(sql):
    return " ".join(h.mensaje for h in verificar_procedimiento_normal(sql) if h.regla in REGLAS)


NO_SE_SUGIERE = {
    "el caso real (UPDATE … FROM … JOIN)": "UPDATE B SET B.NPLAZO = 1 FROM dbo.CaptaCPFProgresivo A\n"
                                           "INNER JOIN dbo.CaptaPlan B ON A.cCtaCod = B.cCtaCod AND A.nNroPlanVig = B.nNroPlan\n"
                                           "WHERE A.cCtaCod = @c",
    "DELETE con JOIN": "DELETE C FROM dbo.CaptacConvenio C INNER JOIN dbo.CaptacConvenioCta CTA ON C.cPersCod = CTA.cPersCod\n"
                       "WHERE CTA.cCtaCod = @c",
    "subconsulta en el SET": "UPDATE dbo.Producto SET nSaldo = (SELECT SUM(nMonto) FROM dbo.MovCap WHERE cCtaCod = @c)\n"
                             "WHERE cCtaCod = @c",
    "subconsulta en el WHERE": "DELETE FROM dbo.Producto WHERE cCtaCod IN (SELECT cCtaCod FROM dbo.CuentasCerradas)",
    "UPDATE con EXISTS": "UPDATE dbo.Producto SET nPrdEstado = 1200\n"
                         "WHERE EXISTS (SELECT 1 FROM dbo.ProductoBloqueosHist H WHERE H.cCtaCod = @c)",
}

SE_SIGUE_SUGIRIENDO = {
    "SELECT normal": ("SELECT @c = cCtaCod FROM dbo.Movimientos WHERE cCtaCod = @c", "Movimientos"),
    "INSERT … SELECT": ("INSERT INTO dbo.Destino (c) SELECT cCtaCod FROM dbo.Movimientos WHERE cCtaCod = @c", "Movimientos"),
    "UPDATE de una temporal": ("CREATE TABLE #T (c VARCHAR(18), n MONEY)\n"
                               "UPDATE A SET A.n = M.nMonto FROM #T A INNER JOIN dbo.Movimientos M ON M.cCtaCod = A.c",
                               "Movimientos"),
    "UPDATE de una variable de tabla": ("DECLARE @T TABLE (c VARCHAR(18), n MONEY)\n"
                                        "UPDATE A SET A.n = M.nMonto FROM @T A INNER JOIN dbo.Movimientos M ON M.cCtaCod = A.c",
                                        "Movimientos"),
    "SELECT después del UPDATE": ("UPDATE dbo.Producto SET nSaldo = 0 WHERE cCtaCod = @c\n"
                                  "SELECT @c = cCtaCod FROM dbo.Movimientos WHERE cCtaCod = @c", "Movimientos"),
}


class NolockEnUpdateDeleteTest(unittest.TestCase):
    def test_no_se_sugiere_en_las_tablas_de_un_update_o_delete(self):
        for caso, cuerpo in NO_SE_SUGIERE.items():
            with self.subTest(caso=caso):
                self.assertEqual(_tablas(_pa(cuerpo)), "", cuerpo)

    def test_se_sigue_sugiriendo_en_lecturas(self):
        for caso, (cuerpo, tabla) in SE_SIGUE_SUGIRIENDO.items():
            with self.subTest(caso=caso):
                self.assertIn(tabla, _tablas(_pa(cuerpo)), cuerpo)

    def test_reportes_sigue_exigiendo_nolock(self):
        # El cambio es solo de Procedimientos: Reportes lleva NOLOCK en toda lectura (usuaria, 1 dic.).
        sql = ("ALTER PROCEDURE dbo.PA_GDD_X_Sel @c VARCHAR(18) AS\nBEGIN\nSET NOCOUNT ON\n"
               "SELECT cCtaCod FROM dbo.Movimientos WHERE cCtaCod = @c\nEND")
        self.assertIn("Movimientos", " ".join(h.mensaje for h in verificar_reporte(sql) if "NOLOCK" in h.regla))


if __name__ == "__main__":
    unittest.main()
