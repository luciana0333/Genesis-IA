"""Falsos positivos de la carpeta PRB05 de Bitbucket (PA_DevolucionesSeguros_Ins_ConciliacionDiaria; usuaria, 8 dic.).

UNION sin ALL: el resultado se inserta en una temporal con PRIMARY KEY / UNIQUE sobre esas columnas; el UNION quita
repetidos que harían fallar el INSERT. La línea marcada es la del UNION, no la del SELECT que sigue.
CASE sin ELSE: «CASE x WHEN 1 … WHEN 2 … END» con «x IN (1, 2)» en el WHERE de la misma consulta; nunca da NULL.
Cada caso trae su contraparte: lo que sí corresponde se sigue marcando.
"""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)


def _hallazgos(codigo, regla):
    return [h for h in validar_estructura(codigo) or [] if h.regla == regla]


def _union(creacion, columnas="(cOperacion)"):
    return ("CREATE PROCEDURE dbo.PA_X AS BEGIN\nSET NOCOUNT ON;\n"
            f"{creacion}\n"
            f"INSERT INTO #Ope{columnas}\n"
            "SELECT o.cOpeCod FROM dbo.Ope o WITH (NOLOCK) WHERE o.bEstado = 1\n"
            "UNION\n"
            "SELECT '300554';\n"
            "SELECT p.cOperacion FROM #Ope p;\nEND")


def _case(where):
    return ("CREATE PROCEDURE dbo.PA_X AS BEGIN\nSET NOCOUNT ON;\n"
            "SELECT CASE s.nSegurosId WHEN 1 THEN '300554' WHEN 2 THEN '300553' WHEN 5 THEN '300561' END AS cOpe\n"
            f"FROM dbo.Seguro s WITH (NOLOCK) WHERE {where};\nEND")


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class TestUnionNecesario(unittest.TestCase):
    def test_temporal_con_pk_inline_no_se_observa(self):
        codigo = _union("CREATE TABLE #Ope (cOperacion VARCHAR(6) NOT NULL PRIMARY KEY CLUSTERED);")
        self.assertEqual(_hallazgos(codigo, "UNION_SIN_ALL"), [])

    def test_temporal_con_pk_de_tabla_no_se_observa(self):
        codigo = _union("CREATE TABLE #Ope (nId INT NOT NULL, cOperacion VARCHAR(6) NOT NULL, "
                        "PRIMARY KEY CLUSTERED (cOperacion));")
        self.assertEqual(_hallazgos(codigo, "UNION_SIN_ALL"), [])

    def test_temporal_con_unique_no_se_observa(self):
        codigo = _union("CREATE TABLE #Ope (cOperacion VARCHAR(6) NOT NULL UNIQUE);")
        self.assertEqual(_hallazgos(codigo, "UNION_SIN_ALL"), [])

    def test_temporal_sin_clave_se_observa_en_la_linea_del_union(self):
        codigo = _union("CREATE TABLE #Ope (cOperacion VARCHAR(6) NOT NULL);")
        hallazgos = _hallazgos(codigo, "UNION_SIN_ALL")
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].linea, 6)  # la del UNION, no la del SELECT siguiente (7)

    def test_pk_en_columna_que_el_insert_no_llena_se_observa(self):
        # La PK es un IDENTITY: los repetidos de cOperacion entran igual, el UNION no es necesario.
        codigo = _union("CREATE TABLE #Ope (nId INT IDENTITY(1,1) PRIMARY KEY, cOperacion VARCHAR(6));")
        self.assertEqual(len(_hallazgos(codigo, "UNION_SIN_ALL")), 1)


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class TestCaseCubiertoPorWhere(unittest.TestCase):
    def test_in_con_los_mismos_valores_no_se_observa(self):
        self.assertEqual(_hallazgos(_case("s.bEstado = 1 AND s.nSegurosId IN (1, 2, 5)"), "CASE_SIN_ELSE"), [])

    def test_in_con_menos_valores_no_se_observa(self):
        self.assertEqual(_hallazgos(_case("s.nSegurosId IN (1, 2)"), "CASE_SIN_ELSE"), [])

    def test_in_con_un_valor_sin_when_se_observa(self):
        self.assertEqual(len(_hallazgos(_case("s.nSegurosId IN (1, 2, 5, 7)"), "CASE_SIN_ELSE")), 1)

    def test_not_in_se_observa(self):
        self.assertEqual(len(_hallazgos(_case("s.nSegurosId NOT IN (1, 2, 5)"), "CASE_SIN_ELSE")), 1)

    def test_in_dentro_de_un_or_se_observa(self):
        self.assertEqual(len(_hallazgos(_case("s.nSegurosId IN (1, 2, 5) OR s.bEstado = 1"), "CASE_SIN_ELSE")), 1)

    def test_in_de_otra_columna_se_observa(self):
        self.assertEqual(len(_hallazgos(_case("s.nTipo IN (1, 2, 5)"), "CASE_SIN_ELSE")), 1)


def _sel(expresion, desde="FROM dbo.T a WITH (NOLOCK) INNER JOIN dbo.C c WITH (NOLOCK) ON c.nId = a.nId"):
    return f"CREATE PROCEDURE dbo.PA_X AS BEGIN\nSET NOCOUNT ON;\nSELECT {expresion} AS cValor\n{desde};\nEND"


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class TestCaseConNullBuscado(unittest.TestCase):
    """Sel_Resumen (8 dic.): el NULL del CASE sin ELSE es a propósito."""

    def test_dentro_de_coalesce_no_se_observa(self):
        codigo = _sel("COALESCE(CASE WHEN LEN(a.cF) = 14 THEN a.cF END, CASE WHEN LEN(a.cG) = 14 THEN a.cG END)")
        self.assertEqual(_hallazgos(codigo, "CASE_SIN_ELSE"), [])

    def test_dentro_de_isnull_no_se_observa(self):
        self.assertEqual(_hallazgos(_sel("ISNULL(CASE WHEN a.nTipo = 1 THEN 'A' END, 'B')"), "CASE_SIN_ELSE"), [])

    def test_devuelve_lo_comparado_no_se_observa(self):
        self.assertEqual(_hallazgos(_sel("CASE WHEN a.cCtaCod <> c.cCtaCod THEN a.cCtaCod END"), "CASE_SIN_ELSE"), [])

    def test_min_igual_max_no_se_observa(self):
        codigo = _sel("CASE WHEN MIN(a.nId) = MAX(a.nId) THEN MIN(a.nId) END", "FROM dbo.T a WITH (NOLOCK) GROUP BY a.cX")
        self.assertEqual(_hallazgos(codigo, "CASE_SIN_ELSE"), [])

    def test_devuelve_otro_valor_se_observa(self):
        self.assertEqual(len(_hallazgos(_sel("CASE WHEN a.cCtaCod <> c.cCtaCod THEN c.cNombre END"), "CASE_SIN_ELSE")), 1)

    def test_nombre_parecido_se_observa(self):
        # a.cCta no es a.cCtaCod: no cuenta como el mismo valor.
        self.assertEqual(len(_hallazgos(_sel("CASE WHEN a.cCtaCod <> c.cCtaCod THEN a.cCta END"), "CASE_SIN_ELSE")), 1)

    def test_dos_when_se_observa(self):
        codigo = _sel("CASE WHEN a.nX > 0 THEN a.nX WHEN a.nY > 0 THEN a.nY END")
        self.assertEqual(len(_hallazgos(codigo, "CASE_SIN_ELSE")), 1)

    def test_literal_se_observa(self):
        self.assertEqual(len(_hallazgos(_sel("CASE WHEN a.nTipo = 1 THEN 1 END"), "CASE_SIN_ELSE")), 1)

    def test_sum_dentro_de_isnull_no_se_observa(self):
        codigo = _sel("ISNULL(SUM(CASE WHEN a.cTipoMoneda = '1' THEN a.nMonto END), 0)", "FROM dbo.T a WITH (NOLOCK)")
        self.assertEqual(_hallazgos(codigo, "CASE_SIN_ELSE"), [])

    def test_sum_dentro_de_coalesce_no_se_observa(self):
        codigo = _sel("COALESCE(SUM(CASE WHEN a.cTipoMoneda = '1' THEN a.nMonto END), 0)", "FROM dbo.T a WITH (NOLOCK)")
        self.assertEqual(_hallazgos(codigo, "CASE_SIN_ELSE"), [])

    def test_sum_suelto_se_observa(self):
        codigo = _sel("SUM(CASE WHEN a.cTipoMoneda = '1' THEN a.nMonto END)", "FROM dbo.T a WITH (NOLOCK)")
        self.assertEqual(len(_hallazgos(codigo, "CASE_SIN_ELSE")), 1)

    def test_case_en_el_valor_por_defecto_de_isnull_se_observa(self):
        codigo = _sel("ISNULL(a.nMonto, CASE WHEN a.nTipo = 1 THEN a.nOtro END)", "FROM dbo.T a WITH (NOLOCK)")
        self.assertEqual(len(_hallazgos(codigo, "CASE_SIN_ELSE")), 1)

    def test_sum_con_otra_expresion_dentro_de_isnull_se_observa(self):
        codigo = _sel("ISNULL(SUM(a.nX + CASE WHEN a.nTipo = 1 THEN a.nMonto END), 0)", "FROM dbo.T a WITH (NOLOCK)")
        self.assertEqual(len(_hallazgos(codigo, "CASE_SIN_ELSE")), 1)

    def test_fuera_de_coalesce_se_observa(self):
        self.assertEqual(len(_hallazgos(_sel("CASE WHEN LEN(a.cF) = 14 THEN a.cG END"), "CASE_SIN_ELSE")), 1)


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class TestUnionConIndiceUnicoDespues(unittest.TestCase):
    def _codigo(self, indice):
        return ("CREATE PROCEDURE dbo.PA_X AS BEGIN\nSET NOCOUNT ON;\n"
                "CREATE TABLE #Cta (nSegurosId INT NOT NULL, cCuenta VARCHAR(26) NOT NULL);\n"
                "INSERT INTO #Cta (nSegurosId, cCuenta)\n"
                "SELECT d.nSegurosId, d.cCuenta FROM dbo.D d WITH (NOLOCK)\n"
                "UNION\n"
                "SELECT 1, '29180924';\n"
                f"{indice}\n"
                "SELECT c.cCuenta FROM #Cta c;\nEND")

    def test_unique_index_despues_no_se_observa(self):
        codigo = self._codigo("CREATE UNIQUE CLUSTERED INDEX IXU_Cta ON #Cta (nSegurosId, cCuenta);")
        self.assertEqual(_hallazgos(codigo, "UNION_SIN_ALL"), [])

    def test_indice_no_unico_se_observa(self):
        codigo = self._codigo("CREATE CLUSTERED INDEX IX_Cta ON #Cta (nSegurosId, cCuenta);")
        self.assertEqual(len(_hallazgos(codigo, "UNION_SIN_ALL")), 1)


if __name__ == "__main__":
    unittest.main()
