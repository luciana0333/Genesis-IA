"""ISNULL sobre columnas (3 nov., idea de la usuaria): validar si la columna acepta NULL con una consulta lista.

La consulta va sobre la tabla física (la temporal solo existe mientras corre el procedimiento): si la columna
es de una temporal que se llena desde una tabla física, se sigue ese camino. No se marca lo que sí puede traer
NULL aunque la tabla no lo tenga: el lado opcional de un LEFT JOIN u OUTER APPLY, agregados, subconsultas,
variables y columnas calculadas.
"""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura
from app.analizadores.scriptdom_mensajes import consulta_de_nulos

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)


def _isnull(sql):
    return [h for h in validar_estructura(sql) if h.regla.startswith("ISNULL_")]


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no está en esta PC (viene con SSMS)")
class IsnullTest(unittest.TestCase):
    def test_update_con_alias_de_una_temporal_que_acepta_null(self):
        # Caso real (22 nov., Tablon.PA_BI_Ins_ColocacSaldoDia): «UPDATE C … FROM #CREDITOS C». El alias C del UPDATE
        # se tomaba como una tabla llamada «C» y salía «C: NCAPVENCIDO». La columna acepta NULL: el ISNULL hace falta.
        sql = ("CREATE TABLE #CREDITOS (cCtaCod VARCHAR(18), NCAPVENCIDO MONEY DEFAULT 0)\n"
               "CREATE TABLE #Saldo (nCapVig MONEY NULL)\n"
               "UPDATE C SET C.NCAPVENCIDO = ISNULL(C.NCAPVENCIDO, 0) + 1 FROM #CREDITOS C\n"
               "UPDATE a SET a.nCapVig = ISNULL(nCapVig, 0) FROM #Saldo a")
        self.assertEqual(_isnull(sql), [])

    def test_isnull_en_el_select_de_una_subconsulta_del_on_no_es_condicion(self):
        # El ISNULL es lo que devuelve la subconsulta, no un filtro: se valida como cualquier ISNULL, no «en condición».
        sql = ("SELECT P.cCtaCod FROM #T P\n"
               "LEFT JOIN dbo.CredProductos CP ON CP.cCredProductos = (SELECT ISNULL(K.nConsEquivalente, K.nConsValor) "
               "FROM dbo.Constante K WHERE K.nConsCod = 1052)")
        self.assertEqual([h.regla for h in _isnull(sql)], ["ISNULL_VALIDAR_NULOS"])
        # Un ISNULL en el WHERE de esa subconsulta sí es una condición.
        filtro = ("SELECT P.cCtaCod FROM #T P\n"
                  "LEFT JOIN dbo.CredProductos CP ON CP.cCredProductos = (SELECT K.nConsValor FROM dbo.Constante K "
                  "WHERE ISNULL(K.nConsEquivalente, 0) = 1)")
        self.assertEqual([h.regla for h in _isnull(filtro)], ["ISNULL_EN_CONDICION"])

    def test_se_marca(self):
        casos = {
            "SELECT ISNULL(c.nSaldo, 0) FROM dbo.Credito c": ("ISNULL_VALIDAR_NULOS", "bajo"),
            "SELECT a FROM dbo.Examen e WHERE ISNULL(e.bEvaluado, 0) = 0": ("ISNULL_EN_CONDICION", "medio"),
            "SELECT ISNULL(c.nSaldo, 0) FROM dbo.Credito c LEFT JOIN dbo.CreditoCuota q ON q.cCtaCod = c.cCtaCod":
                ("ISNULL_VALIDAR_NULOS", "bajo"),
            "CREATE TABLE #R (nSaldo DECIMAL(18,2) NOT NULL)\nSELECT ISNULL(nSaldo, 0) FROM #R":
                ("ISNULL_EN_COLUMNA_NOT_NULL", "medio"),
            "CREATE TABLE #R (cCtaCod VARCHAR(18), nSaldo DECIMAL(18,2))\n"
            "INSERT INTO #R (cCtaCod, nSaldo) SELECT c.cCtaCod, c.nSaldo FROM dbo.Credito c\n"
            "SELECT ISNULL(r.nSaldo, 0) FROM #R r": ("ISNULL_VALIDAR_NULOS", "bajo"),
            "SELECT c.cCtaCod, c.nSaldo AS nSaldoActual INTO #R FROM dbo.Credito c\nSELECT ISNULL(nSaldoActual, 0) FROM #R":
                ("ISNULL_VALIDAR_NULOS", "bajo"),
        }
        for sql, (regla, severidad) in casos.items():
            with self.subTest(sql=sql):
                hallazgos = _isnull(sql)
                self.assertEqual([(h.regla, h.severidad.value) for h in hallazgos], [(regla, severidad)])

    def test_no_se_marca(self):
        for sql in (
            "SELECT ISNULL(q.nMonto, 0) FROM dbo.Credito c LEFT JOIN dbo.CreditoCuota q ON q.cCtaCod = c.cCtaCod",
            "SELECT ISNULL(x.nMonto, 0) FROM dbo.Credito c OUTER APPLY (SELECT TOP 1 nMonto FROM dbo.CreditoCuota q "
            "WHERE q.cCtaCod = c.cCtaCod ORDER BY nCuota) x",
            "SELECT ISNULL(SUM(c.nSaldo), 0) FROM dbo.Credito c",
            "DECLARE @n INT = NULL\nSELECT ISNULL(@n, 0)",
            "SELECT ISNULL((SELECT MAX(nSaldo) FROM dbo.Credito), 0)",
            "CREATE TABLE #R (nTotal DECIMAL(18,2))\nINSERT INTO #R (nTotal) SELECT SUM(c.nSaldo) FROM dbo.Credito c\n"
            "SELECT ISNULL(nTotal, 0) FROM #R",
            "CREATE TABLE #R (nMonto DECIMAL(18,2))\nINSERT INTO #R (nMonto) SELECT q.nMonto FROM dbo.Credito c "
            "LEFT JOIN dbo.CreditoCuota q ON q.cCtaCod = c.cCtaCod\nSELECT ISNULL(nMonto, 0) FROM #R",
            "CREATE TABLE #R (nMonto DECIMAL(18,2))\nINSERT INTO #R (nMonto) SELECT a.nMonto FROM dbo.A a\n"
            "INSERT INTO #R (nMonto) SELECT b.nOtro FROM dbo.B b\nSELECT ISNULL(nMonto, 0) FROM #R",
            # 18 nov. (PA del correo): la columna de la CTE viene de una variable, que sí puede llegar en NULL.
            "DECLARE @cCopia VARCHAR(300)\n;WITH MP AS (SELECT @cCopia AS cCopia, c.nId FROM dbo.Credito c)\n"
            "SELECT ISNULL(MP.cCopia, '') FROM MP",
            "DECLARE @cCopia VARCHAR(300)\n;WITH MensajesPreparados AS (SELECT @cCopia AS cCopiaDestinatarios)\n"
            "SELECT ISNULL(cCopiaDestinatarios, '') FROM MensajesPreparados",
        ):
            with self.subTest(sql=sql):
                self.assertEqual(_isnull(sql), [])

    def test_temporal_dice_de_donde_se_llena_y_una_consulta_para_todo(self):
        sql = ("CREATE TABLE #R (cCtaCod VARCHAR(18), nSaldo DECIMAL(18,2))\n"
               "INSERT INTO #R (cCtaCod, nSaldo) SELECT c.cCtaCod, c.nSaldo FROM dbo.Credito c\n"
               "SELECT ISNULL(r.nSaldo, 0), ISNULL(c.nMora, 0) FROM #R r JOIN dbo.Credito c ON c.cCtaCod = r.cCtaCod")
        hallazgo = _isnull(sql)[0]
        # Texto de la usuaria (18 nov.): cada columna una vez, con su tabla física y la temporal por la que pasa.
        self.assertEqual(
            hallazgo.mensaje,
            "Se identificó el uso de ISNULL en las columnas nSaldo (a través de #R) y nMora de dbo.Credito. "
            "Se recomienda validar si estas columnas permiten valores NULL. De no permitirlos, se puede "
            "retirar el ISNULL, ya que no sería necesario.",
        )
        self.assertIn("TABLE_NAME = 'Credito' AND COLUMN_NAME IN ('nSaldo', 'nMora')", hallazgo.consulta)

    def test_misma_columna_varias_veces_se_nombra_una_vez(self):
        # 18 nov.: ISNULL(G.NORDEN,0) 3 veces y ISNULL(MB.NIDDESCTRX,0) 1 vez decía «4 casos» y mostraba 2.
        sql = ("CREATE TABLE #M (nMovNro INT, nIdDescTrx INT)\n"
               "INSERT INTO #M (nMovNro, nIdDescTrx) SELECT d.nMovNro, d.nIdDescTrx FROM dbo.MovCap d\n"
               "SELECT ISNULL(G.nOrden, 0), ISNULL(M.nIdDescTrx, 0)\nFROM #M M JOIN dbo.OpeTpo G ON G.nMovNro = M.nMovNro\n"
               "ORDER BY ISNULL(G.nOrden, 0), ISNULL(G.nOrden, 0) DESC")
        hallazgo = _isnull(sql)[0]
        self.assertTrue(hallazgo.mensaje.startswith(
            "Se identificó el uso de ISNULL en las columnas nOrden de dbo.OpeTpo y nIdDescTrx de dbo.MovCap "
            "(a través de #M). "), hallazgo.mensaje)
        self.assertNotIn("casos", hallazgo.mensaje)
        self.assertEqual(hallazgo.lineas, [3, 5])  # las líneas van arriba, en la tarjeta

    def test_desde_tres_tablas_va_como_tabla(self):
        # 18 nov.: desde 3 tablas, Tabla | Columnas (como «COLLATE no especificado»); cada columna una vez por fila.
        sql = ("CREATE TABLE #M (nIdDescTrx INT, nMonto MONEY)\n"
               "INSERT INTO #M (nIdDescTrx, nMonto) SELECT d.nIdDescTrx, d.nMonto FROM dbo.MovCap d\n"
               "SELECT ISNULL(c.nSaldo, 0), ISNULL(c.nMora, 0), ISNULL(G.nOrden, 0), ISNULL(M.nIdDescTrx, 0),\n"
               "       ISNULL(M.nMonto, 0), ISNULL(G.nOrden, 1)\n"
               "FROM #M M JOIN dbo.OpeTpo G ON 1 = 1 JOIN dbo.Credito c ON 1 = 1")
        hallazgo = _isnull(sql)[0]
        self.assertTrue(hallazgo.mensaje.startswith(
            "Se identificó el uso de ISNULL en las siguientes columnas: dbo.Credito: nSaldo, nMora; dbo.OpeTpo: nOrden; "
            "dbo.MovCap: nIdDescTrx, nMonto (a través de #M). Se recomienda validar si estas columnas"), hallazgo.mensaje)
        self.assertEqual([(g["nombre"], g["columnas"]) for g in hallazgo.grupos],
                         [("dbo.Credito", "nSaldo, nMora"), ("dbo.OpeTpo", "nOrden"),
                          ("dbo.MovCap", "nIdDescTrx, nMonto (a través de #M)")])
        # Cada ISNULL es una parada de «Ver en el código» (nOrden dos veces).
        self.assertEqual(sum(len(g["lineas"]) for g in hallazgo.grupos), 6)

    def test_dos_tablas_sigue_en_una_frase(self):
        hallazgo = _isnull("SELECT ISNULL(c.nSaldo, 0), ISNULL(G.nOrden, 0) FROM dbo.Credito c JOIN dbo.OpeTpo G ON 1 = 1")[0]
        self.assertIsNone(getattr(hallazgo, "grupos", None))
        self.assertIn("en las columnas nSaldo de dbo.Credito y nOrden de dbo.OpeTpo.", hallazgo.mensaje)

    def test_una_columna_en_singular(self):
        self.assertEqual(
            _isnull("SELECT ISNULL(c.nSaldo, 0) FROM dbo.Credito c")[0].mensaje,
            "Se identificó el uso de ISNULL en la columna nSaldo de dbo.Credito. Se recomienda validar si esta columna "
            "permite valores NULL. De no permitirlos, se puede retirar el ISNULL, ya que no sería necesario.",
        )

    def test_condicion_propone_la_reescritura(self):
        hallazgo = _isnull("SELECT a FROM dbo.Examen e WHERE ISNULL(e.bEvaluado, 0) = 0")[0]
        self.assertTrue(hallazgo.mensaje.endswith(
            "(si los acepta, se puede reescribir sin la función: (e.bEvaluado = 0 OR e.bEvaluado IS NULL))."))


class ConsultaTest(unittest.TestCase):
    def test_otra_base_y_sin_esquema(self):
        consulta = consulta_de_nulos([
            {"tabla": "dbo.Credito", "columna": "nSaldo"},
            {"tabla": "DBCMACICA.dbo.RHCargos", "columna": "cRHAreaCod"},
            {"tabla": "Agencia", "columna": "cNombre"},
        ])
        self.assertIn("FROM INFORMATION_SCHEMA.COLUMNS", consulta)
        self.assertIn("FROM DBCMACICA.INFORMATION_SCHEMA.COLUMNS", consulta)
        self.assertIn("(TABLE_NAME = 'Agencia' AND COLUMN_NAME IN ('cNombre'))", consulta)
        self.assertIn("\nUNION ALL\n", consulta)
        self.assertTrue(consulta.endswith("ORDER BY TABLE_NAME, COLUMN_NAME;"))


if __name__ == "__main__":
    unittest.main()


class IsnullSinRepetirColumnasTest(unittest.TestCase):
    """Caso real (30 nov., DUN.PA_Proyeccion_Ins_ConsolidadoProyecciones): la misma columna leída directo de la tabla
    y a través de una temporal salía dos veces («nCapVig, …, nCapVig (a través de #Det)»)."""

    def test_cada_columna_una_sola_vez_con_sus_caminos(self):
        from app.analizadores.scriptdom_mensajes import mensaje_isnull_validar_partes
        tabla = "BI.TABLON.CarteraCreditos"
        hechos = [{"tabla": tabla, "columna": c, "linea": 181} for c in ("nCapVig", "nCapJud")]
        hechos += [{"tabla": tabla, "columna": c, "linea": 258, "temporal": "#Det", "columnaTemporal": c}
                   for c in ("nCapVig", "nCapJud")]
        hechos.append({"tabla": tabla, "columna": "provision_real", "linea": 259, "temporal": "#Det",
                       "columnaTemporal": "nProvisionReal"})
        problema, _ = mensaje_isnull_validar_partes(hechos)
        self.assertEqual(problema, "Se identificó el uso de ISNULL en las columnas nCapVig y nCapJud (directamente y "
                                   "a través de #Det) y provision_real (a través de #Det.nProvisionReal) de "
                                   "BI.TABLON.CarteraCreditos.")
