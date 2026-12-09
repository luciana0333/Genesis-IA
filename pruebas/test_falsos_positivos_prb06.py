"""Falsos positivos de la carpeta PRB06 de Bitbucket (pa_RiesgosAnexo15A; usuaria, 9 dic.).

- Columna numérica con texto: «nMoneda = '1'» cuando nMoneda es el alias de SUBSTRING(...) en una subconsulta.
- Función sobre columna: DATEADD(DAY, 1, a.dFecha) con «a» de la consulta de afuera (valor fijo en la subconsulta).
- División sin NULLIF: SUM(x) / COUNT(*) (con filas COUNT ≥ 1; sin filas, NULL / 0 = NULL, sin error).
- CASE sin ELSE: WHEN x IN (…) … WHEN x NOT IN (los mismos) … WHEN x IS NULL cubre todo valor.
Cada caso trae su contraparte: lo que sí corresponde se sigue marcando.
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)


def _val(codigo, regla):
    return [h for h in validar_estructura(codigo) or [] if h.regla == regla]


def _bp(codigo, regla):
    return [h for h in verificar_procedimiento_normal(codigo) if h.regla == regla]


def _pa(cuerpo):
    return f"CREATE PROCEDURE dbo.PA_X AS\nBEGIN\nSET NOCOUNT ON;\n{cuerpo}\nEND"


class TestNumeroConTextoAliasDeTexto(unittest.TestCase):
    def _consulta(self, expresion):
        return _pa("SELECT 1 FROM #Previa p\n"
                   "SELECT CASE WHEN nNroCol = 1 AND nMoneda = '1' THEN 46 END, Total\n"
                   f"FROM (SELECT SUM(cs.nImporte) AS Total, cs.nNroCol, {expresion} nMoneda\n"
                   "      FROM dbo.Saldos cs WITH (NOLOCK) GROUP BY cs.nNroCol, cs.cCtaContCod) X;")

    def test_alias_de_substring_no_se_observa(self):
        self.assertEqual(_bp(self._consulta("SUBSTRING(cs.cCtaContCod, 3, 1)"), "COLUMNA_NUMERICA_CON_TEXTO"), [])

    def test_alias_de_cast_a_varchar_no_se_observa(self):
        self.assertEqual(_bp(self._consulta("CAST(cs.nMon AS VARCHAR(1)) AS"), "COLUMNA_NUMERICA_CON_TEXTO"), [])

    def test_alias_de_cast_a_int_se_observa(self):
        self.assertEqual(len(_bp(self._consulta("CAST(cs.cMon AS INT) AS"), "COLUMNA_NUMERICA_CON_TEXTO")), 1)

    def test_columna_de_tabla_con_alias_se_sigue_observando(self):
        codigo = _pa("SELECT SUBSTRING(c.cCta, 3, 1) nMoneda FROM dbo.Cta c WITH (NOLOCK);\n"
                     "SELECT s.nId FROM dbo.Saldo s WITH (NOLOCK) WHERE s.nMoneda = '1';")
        self.assertEqual(len(_bp(codigo, "COLUMNA_NUMERICA_CON_TEXTO")), 1)


def _tipo_cambio(columna):
    return _pa("SELECT a.cCta, ISNULL(a.nImporte, 0) / ISNULL((SELECT TOP 1 t.nValFijo FROM dbo.TipoCambio t WITH (NOLOCK)\n"
               f"  WHERE CAST(t.dFecCamb AS DATE) = DATEADD(DAY, 1, {columna}) ORDER BY t.dFecCamb DESC), 1)\n"
               "FROM dbo.CtaSaldo a WITH (NOLOCK);")


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class TestFuncionSobreColumnaDeAfuera(unittest.TestCase):
    def test_columna_de_la_consulta_externa_no_se_observa(self):
        self.assertEqual(_val(_tipo_cambio("a.dCtaSaldoFecha"), "FUNCION_SOBRE_COLUMNA"), [])

    def test_columna_de_la_misma_subconsulta_se_observa(self):
        self.assertTrue(_val(_tipo_cambio("t.dFecCamb"), "FUNCION_SOBRE_COLUMNA"))

    def test_consulta_simple_se_sigue_observando(self):
        codigo = _pa("SELECT a.cCta FROM dbo.CtaSaldo a WITH (NOLOCK) WHERE DATEADD(DAY, 1, a.dFecha) = '20240101';")
        self.assertTrue(_val(codigo, "FUNCION_SOBRE_COLUMNA"))


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class TestDivisionEntreCount(unittest.TestCase):
    def _division(self, expresion, extra=""):
        return _pa(f"SELECT ROUND({expresion}, 2) FROM dbo.Fecha f WITH (NOLOCK) {extra};")

    def test_sum_entre_count_estrella_no_se_observa(self):
        self.assertEqual(_val(self._division("SUM(f.nSaldo) / COUNT(*)"), "DIVISION_SIN_NULLIF"), [])

    def test_sum_entre_count_uno_no_se_observa(self):
        self.assertEqual(_val(self._division("SUM(f.nSaldo) / COUNT(1)"), "DIVISION_SIN_NULLIF"), [])

    def test_con_group_by_no_se_observa(self):
        codigo = _pa("SELECT f.nMes, 100 / COUNT(*) FROM dbo.Fecha f WITH (NOLOCK) GROUP BY f.nMes;")
        self.assertEqual(_val(codigo, "DIVISION_SIN_NULLIF"), [])

    def test_valor_fijo_entre_count_sin_group_by_se_observa(self):
        # Sin filas: 100 / 0 falla.
        self.assertTrue(_val(self._division("100 / COUNT(*)"), "DIVISION_SIN_NULLIF"))

    def test_count_de_columna_se_observa(self):
        # COUNT(col) es 0 si la columna viene toda en NULL, aunque haya filas.
        self.assertTrue(_val(self._division("SUM(f.nSaldo) / COUNT(f.nOtra)"), "DIVISION_SIN_NULLIF"))


def _case(ultimos):
    return _pa("SELECT CASE WHEN p.cTpo IN ('1010', '1020') THEN 'ESTADO'\n"
               "  WHEN p.cTpo IN ('2052') THEN 'AFP'\n"
               "  WHEN p.cTpo = '2051' THEN 'SEGUROS'\n"
               f"  {ultimos} END AS cGrupo\nFROM dbo.Persona p WITH (NOLOCK);")


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class TestCaseQueCubreTodo(unittest.TestCase):
    def test_in_not_in_y_is_null_no_se_observa(self):
        codigo = _case("WHEN p.cTpo NOT IN ('1010', '1020', '2051', '2052') THEN 'OTROS' WHEN p.cTpo IS NULL THEN 'OTROS'")
        self.assertEqual(_val(codigo, "CASE_SIN_ELSE"), [])

    def test_sin_is_null_se_observa(self):
        # El NULL no cumple el NOT IN: llega al ELSE y da NULL.
        codigo = _case("WHEN p.cTpo NOT IN ('1010', '1020', '2051', '2052') THEN 'OTROS'")
        self.assertTrue(_val(codigo, "CASE_SIN_ELSE"))

    def test_not_in_con_un_valor_no_cubierto_se_observa(self):
        # '3000' no cumple ningún WHEN.
        codigo = _case("WHEN p.cTpo NOT IN ('1010', '1020', '2051', '2052', '3000') THEN 'OTROS' "
                       "WHEN p.cTpo IS NULL THEN 'OTROS'")
        self.assertTrue(_val(codigo, "CASE_SIN_ELSE"))

    def test_otra_columna_se_observa(self):
        codigo = _case("WHEN p.cOtro NOT IN ('1010', '1020', '2051', '2052') THEN 'OTROS' WHEN p.cTpo IS NULL THEN 'OTROS'")
        self.assertTrue(_val(codigo, "CASE_SIN_ELSE"))


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class TestDistinctConJoinQueSoloFiltra(unittest.TestCase):
    """pa_RiesgosAnexo15B L1012: el JOIN con Persona solo filtra; las repetidas vienen de #DetalleCapta."""

    def _distinct(self, select, on="P.cPersCod = PC.cPersCod", tipo="INNER JOIN"):
        return _pa(f"SELECT DISTINCT {select}\nFROM #DetalleCapta PC\n"
                   f"{tipo} dbo.Persona P WITH (NOLOCK) ON {on}\nWHERE P.cPersNombre LIKE 'COOPERATIVA%';")

    def test_join_por_la_columna_devuelta_no_se_observa(self):
        self.assertEqual(_val(self._distinct("PC.cPersCod"), "DISTINCT_CON_JOIN"), [])

    def test_igualdad_escrita_al_reves_no_se_observa(self):
        self.assertEqual(_val(self._distinct("PC.cPersCod", on="PC.cPersCod = P.cPersCod"), "DISTINCT_CON_JOIN"), [])

    def test_columna_de_la_otra_tabla_se_observa(self):
        # P.cPersNombre puede repetirse por el JOIN: el DISTINCT sí puede estar ocultando algo.
        self.assertTrue(_val(self._distinct("PC.cPersCod, P.cPersNombre"), "DISTINCT_CON_JOIN"))

    def test_join_por_otra_columna_se_observa(self):
        self.assertTrue(_val(self._distinct("PC.cPersCod", on="P.cPersCod = PC.cCtaCod"), "DISTINCT_CON_JOIN"))

    def test_columna_sin_alias_se_observa(self):
        self.assertTrue(_val(self._distinct("cPersCod"), "DISTINCT_CON_JOIN"))

    def test_un_join_que_no_une_por_lo_devuelto_se_observa(self):
        codigo = _pa("SELECT DISTINCT PC.cPersCod FROM #DetalleCapta PC\n"
                     "INNER JOIN dbo.Persona P WITH (NOLOCK) ON P.cPersCod = PC.cPersCod\n"
                     "INNER JOIN dbo.Producto R WITH (NOLOCK) ON R.cCtaCod = PC.cCtaCod;")
        self.assertTrue(_val(codigo, "DISTINCT_CON_JOIN"))


def _union_suma(externo, union="UNION"):
    return _pa(f"SELECT X.moneda, {externo}\nFROM (\n"
               "  SELECT a.moneda, SUM(a.nSaldo) AS nSaldo FROM #PlazoFijo a GROUP BY a.moneda\n"
               f"  {union}\n"
               "  SELECT b.moneda, SUM(b.nSaldo) FROM #Cts b GROUP BY b.moneda\n"
               ") X\nGROUP BY X.moneda;")


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class TestUnionAntesDeSumar(unittest.TestCase):
    """pa_RiesgosAnexo15A L841 / 15B L1114: 1500 + 1500 da 1500 con UNION (comprobado en SQL Server)."""

    def test_union_que_luego_se_suma_es_alto(self):
        codigo = _union_suma("SUM(X.nSaldo)")
        hallazgos = _val(codigo, "UNION_EN_SUMA")
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].severidad.value, "alto")
        self.assertEqual(hallazgos[0].linea, 7)  # la línea del UNION
        self.assertEqual(_val(codigo, "UNION_SIN_ALL"), [])  # una sola tarjeta

    def test_suma_dentro_de_isnull_o_round(self):
        self.assertTrue(_val(_union_suma("ROUND(ISNULL(SUM(X.nSaldo), 0), 2)"), "UNION_EN_SUMA"))

    def test_union_all_no_se_observa(self):
        codigo = _union_suma("SUM(X.nSaldo)", "UNION ALL")
        self.assertEqual(_val(codigo, "UNION_EN_SUMA") + _val(codigo, "UNION_SIN_ALL"), [])

    def test_sin_suma_sigue_como_union_sin_all(self):
        codigo = _union_suma("MAX(X.nSaldo)")
        self.assertEqual(_val(codigo, "UNION_EN_SUMA"), [])
        self.assertEqual(len(_val(codigo, "UNION_SIN_ALL")), 1)

    def test_union_suelto_sigue_como_union_sin_all(self):
        codigo = _pa("SELECT a.moneda FROM #PlazoFijo a\nUNION\nSELECT b.moneda FROM #Cts b;")
        self.assertEqual(_val(codigo, "UNION_EN_SUMA"), [])
        self.assertEqual(len(_val(codigo, "UNION_SIN_ALL")), 1)

    def test_suma_en_subconsulta_de_otra_columna_no_cuenta(self):
        codigo = _union_suma("(SELECT SUM(c.n) FROM #Otra c) AS nTotal")
        self.assertEqual(_val(codigo, "UNION_EN_SUMA"), [])


if __name__ == "__main__":
    unittest.main()
