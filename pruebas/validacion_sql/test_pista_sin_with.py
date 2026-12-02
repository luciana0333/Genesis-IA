"""
PISTA_SIN_WITH (bajo, usuaria 1 dic., CANALES.PA_CCE_Inmediatas_ExtTransfInterbancaria): «FROM NETLogTrx (NOLOCK)»
sin WITH. Funciona, pero SQL Server la cuenta como función obsoleta («Table hint without WITH», contador de
Deprecated Features, probado en su SQLEXPRESS). Lo correcto: WITH (NOLOCK).
"""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)
REGLA = "PISTA_SIN_WITH"

SE_MARCA = {
    "JOIN con alias (el caso real)": "SELECT B.nID FROM TIB.Recibidas A JOIN NETConciliaciones B (NOLOCK) ON A.nID = B.nID",
    "FROM sin alias": "SELECT nID FROM NETLogTrx (NOLOCK) WHERE bEstado = 1",
    "con AS": "SELECT c.nId FROM dbo.Captaciones AS c (NOLOCK)",
    "otra pista": "SELECT nId FROM dbo.Mov (READUNCOMMITTED)",
    "minúsculas": "select nid from dbo.mov m (nolock)",
}

NO_SE_MARCA = {
    "WITH (NOLOCK)": "SELECT nID FROM NETLogTrx WITH (NOLOCK) WHERE bEstado = 1",
    "WITH(NOLOCK) pegado": "SELECT nID FROM NETLogTrx WITH(NOLOCK)",
    "con alias y WITH": "SELECT c.nId FROM dbo.Captaciones c WITH (NOLOCK) JOIN dbo.Producto p WITH (NOLOCK) ON p.cCtaCod = c.cCtaCod",
    "UPDATE con WITH": "UPDATE dbo.Mov WITH (ROWLOCK) SET nMovFlag = 2 WHERE nMovNro = 1",
    "función de tabla con paréntesis": "SELECT a.RetornoIso FROM dbo.FN_Codigo(1, 2, 157) a",
    "sin pista": "SELECT nID FROM NETLogTrx WHERE bEstado = 1",
    "subconsulta entre paréntesis": "SELECT x.n FROM (SELECT nId AS n FROM dbo.Mov WITH (NOLOCK)) x",
    "INDEX con WITH": "SELECT nMovNro FROM dbo.Mov WITH (NOLOCK, INDEX(Ind_cMovNro))",
}


@unittest.skipUnless(HAY_SCRIPTDOM, "Requiere ScriptDom (SSMS)")
class PistaSinWithTest(unittest.TestCase):
    def _hallazgos(self, sql):
        return [h for h in validar_estructura(sql) if h.regla == REGLA]

    def test_se_marca_bajo(self):
        for caso, sql in SE_MARCA.items():
            with self.subTest(caso=caso):
                hallazgos = self._hallazgos(sql)
                self.assertEqual(len(hallazgos), 1, sql)
                self.assertEqual(hallazgos[0].severidad.value, "bajo")
                self.assertIn("WITH (", hallazgos[0].mensaje)

    def test_no_se_marca(self):
        for caso, sql in NO_SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertEqual(self._hallazgos(sql), [], sql)

    QUE_HACER = ("Se recomienda utilizar WITH (NOLOCK) en lugar de (NOLOCK), ya que esta última sintaxis está obsoleta "
                 "y podría dejar de ser compatible en futuras versiones de SQL Server.")

    def _mensaje(self, tablas, pista="NOLOCK"):
        sql = "\n".join(f"SELECT 1 FROM {tabla} ({pista})" for tabla in tablas)
        hallazgos = self._hallazgos(sql)
        self.assertEqual(len(hallazgos), 1)
        return hallazgos[0].mensaje

    def test_texto_de_la_usuaria_una_tabla(self):
        self.assertEqual(self._mensaje(["NETLogTrx"]),
                         "Se identificó una tabla que utiliza (NOLOCK) sin la palabra clave WITH: NETLogTrx. " + self.QUE_HACER)

    def test_texto_de_la_usuaria_tres_tablas_en_el_parrafo(self):
        self.assertEqual(self._mensaje(["NETConciliaciones", "NETLogTrx", "Captaciones"]),
                         "Se identificaron 3 tablas que utilizan (NOLOCK) sin la palabra clave WITH: NETConciliaciones, "
                         "NETLogTrx y Captaciones. " + self.QUE_HACER)

    def test_mas_de_tres_tablas_para_cajitas(self):
        mensaje = self._mensaje(["Mov", "MovCap", "Producto", "Captaciones", "Persona"])
        self.assertTrue(mensaje.startswith("Se identificaron 5 tablas que utilizan (NOLOCK) sin la palabra clave WITH: "
                                           "Mov; MovCap; Producto; Captaciones; Persona. "), mensaje)

    def test_otra_pista_nombra_la_suya(self):
        self.assertIn("utilizar WITH (ROWLOCK) en lugar de (ROWLOCK)", self._mensaje(["Mov"], pista="ROWLOCK"))

    def test_la_misma_tabla_dos_veces_se_nombra_una_vez(self):
        self.assertIn("una tabla que utiliza (NOLOCK)", self._mensaje(["NETLogTrx", "NETLogTrx"]))
