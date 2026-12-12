# -*- coding: utf-8 -*-
"""LEFT JOIN cuyas columnas no se usan (usuaria, 11 dic., PRB11 dbo.pa_RiesgosReporteCifrasBalance L263: se une
#ColocCalifProvProcTotal ccp y solo se suman columnas de CC). En bajo: que validen si es necesario."""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)
TEMPORALES = ("CREATE TABLE #C (cCtaCod VARCHAR(18), dFecha DATE, nSaldoCap MONEY)\n"
              "CREATE TABLE #P (cCtaCod VARCHAR(18), dFechaCierre DATE, nProv MONEY)\n")


def _casos(consulta):
    return [h for h in validar_estructura((TEMPORALES if "#" in consulta else "") + consulta) if h.regla == "LEFT_JOIN_SIN_USO"]


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class LeftJoinSinUso(unittest.TestCase):
    def test_caso_real(self):
        [hallazgo] = _casos("DECLARE @n MONEY\nSELECT @n = SUM(CC.nSaldoCap) FROM #C CC\n"
                            "LEFT JOIN #P ccp ON CC.cCtaCod = ccp.cCtaCod AND CC.dFecha = ccp.dFechaCierre\n"
                            "WHERE CC.nSaldoCap > 0")
        self.assertEqual(hallazgo.severidad.value, "bajo")
        self.assertEqual(hallazgo.linea, 5)
        self.assertEqual(hallazgo.mensaje,
                         "Se identificó un LEFT JOIN con #P (ccp) cuyas columnas no se usan en la consulta. Se recomienda "
                         "validar si es necesario y, si no lo es, retirarlo, ya que no aporta datos al resultado y, si "
                         "encuentra más de una fila por registro, repite las filas y los totales (SUM, COUNT) salen mayores.")

    def test_tablas_fisicas_y_varios_casos(self):
        consulta = ("SELECT a.cCodCta, COUNT(*) FROM dbo.Cuenta a LEFT JOIN dbo.Persona p ON p.cPersCod = a.cPersCod\n"
                    "LEFT OUTER JOIN dbo.Agencia g ON g.cAgeCod = a.cAgeCod GROUP BY a.cCodCta")
        [hallazgo] = _casos(consulta)  # una regla = una tarjeta, con sus 2 casos
        self.assertEqual(hallazgo.lineas, [1, 2])
        self.assertIn("Se identificaron 2 LEFT JOIN cuyas columnas no se usan en la consulta: dbo.Persona (p) y "
                      "dbo.Agencia (g). Se recomienda validar si son necesarios", hallazgo.mensaje)

    def test_no_se_marca(self):
        for consulta in (
            "SELECT CC.cCtaCod, ccp.nProv FROM #C CC LEFT JOIN #P ccp ON CC.cCtaCod = ccp.cCtaCod",       # se usa
            "SELECT CC.cCtaCod FROM #C CC LEFT JOIN #P ccp ON CC.cCtaCod = ccp.cCtaCod WHERE ccp.cCtaCod IS NULL",  # anti-join
            "SELECT CC.cCtaCod FROM #C CC LEFT JOIN #P ccp ON CC.cCtaCod = ccp.cCtaCod ORDER BY ccp.dFechaCierre",
            "SELECT * FROM #C CC LEFT JOIN #P ccp ON CC.cCtaCod = ccp.cCtaCod",                            # SELECT *
            "SELECT CC.cCtaCod, ccp.* FROM #C CC LEFT JOIN #P ccp ON CC.cCtaCod = ccp.cCtaCod",
            "SELECT CC.cCtaCod, nProv FROM #C CC LEFT JOIN #P ccp ON CC.cCtaCod = ccp.cCtaCod",           # sin alias: puede ser de ccp
            "SELECT CC.cCtaCod FROM #C CC INNER JOIN #P ccp ON CC.cCtaCod = ccp.cCtaCod",                 # INNER filtra
            "SELECT CC.cCtaCod, x.n FROM #C CC LEFT JOIN #P ccp ON CC.cCtaCod = ccp.cCtaCod\n"
            "LEFT JOIN (SELECT cCtaCod, 1 n FROM #P) x ON x.cCtaCod = ccp.cCtaCod",                     # lo usa otro ON
            "SELECT CC.cCtaCod FROM #C CC LEFT JOIN #P ccp ON CC.cCtaCod = ccp.cCtaCod\n"
            "WHERE EXISTS (SELECT 1 FROM #P z WHERE z.nProv = ccp.nProv)",                              # en una subconsulta
            "SELECT CC.cCtaCod, CASE WHEN ccp.cCtaCod IS NULL THEN 0 ELSE 1 END FROM #C CC\n"
            "LEFT JOIN #P ccp ON CC.cCtaCod = ccp.cCtaCod",
        ):
            with self.subTest(consulta):
                self.assertEqual(_casos(consulta), [])


if __name__ == "__main__":
    unittest.main()
