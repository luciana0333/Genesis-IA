"""
TOP_SIN_ORDER_BY cuando la variable solo se usa en «IS NULL» (usuaria, 2 dic., CAPTACIONES.AperNorE_InsCuentaCtsDigital_SP):
«SET @IdCanalElect = (SELECT TOP 1 nIdCtaAfiliacion FROM … WHERE …) … IF (@IdCanalElect IS NULL)». Solo pregunta si
existe algún registro: da igual qué fila traiga. Si la variable se usa en cualquier otra parte, se sigue marcando.
"""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)
REGLA = "TOP_SIN_ORDER_BY"
DECLARA = "DECLARE @Id INT, @c VARCHAR(18) = '1', @n INT\n"
SET_TOP = "SET @Id = (SELECT TOP 1 nId FROM GENERAL.CtaAfiliacion WHERE cCtaCod = @c)\n"

NO_SE_MARCA = {
    "el caso real (SET + IF IS NULL)": DECLARA + SET_TOP + "IF (@Id IS NULL) INSERT INTO dbo.T (c) VALUES (@c)",
    "IS NOT NULL": DECLARA + SET_TOP + "IF @Id IS NOT NULL PRINT 'existe'",
    "SELECT TOP 1 @v = …": DECLARA + "SELECT TOP 1 @Id = nId FROM dbo.T WHERE c = @c\nIF @Id IS NULL RETURN",
    "DECLARE @v = (SELECT TOP 1 …)": "DECLARE @c VARCHAR(18) = '1'\n"
                                     "DECLARE @Id INT = (SELECT TOP 1 nId FROM dbo.T WHERE c = @c)\n"
                                     "IF @Id IS NULL RETURN",
    "dentro de un WHILE": DECLARA + "WHILE @n < 3\nBEGIN\n " + SET_TOP + " IF (@Id IS NULL) PRINT 'x'\n"
                          " SET @n = @n + 1\nEND",
    "varias preguntas IS NULL": DECLARA + SET_TOP + "IF @Id IS NULL PRINT 'a'\nWHILE @Id IS NOT NULL SET @Id = NULL",
    "IS NULL dentro de un CASE": DECLARA + SET_TOP + "SELECT CASE WHEN @Id IS NULL THEN 0 ELSE 1 END",
    "IS NULL con paréntesis": DECLARA + SET_TOP + "IF ((@Id) IS NULL) PRINT 'x'",
    "dos variables, ambas solo IS NULL": DECLARA + "SELECT TOP 1 @Id = nId, @n = nTipo FROM dbo.T WHERE c = @c\n"
                                         "IF @Id IS NULL OR @n IS NULL RETURN",
}

SE_MARCA = {
    "se usa en un INSERT": DECLARA + SET_TOP + "IF @Id IS NULL RETURN\nINSERT INTO dbo.T2 (nId) VALUES (@Id)",
    "se usa en un WHERE": DECLARA + SET_TOP + "IF @Id IS NOT NULL UPDATE dbo.T SET b = 1 WHERE nId = @Id",
    "se usa en ISNULL()": DECLARA + SET_TOP + "SET @n = ISNULL(@Id, 0)",
    "se compara con un valor": DECLARA + SET_TOP + "IF @Id = 5 PRINT 'x'",
    "se devuelve en OUTPUT": DECLARA + SET_TOP + "IF @Id IS NULL RETURN\nEXEC dbo.P @Id OUTPUT",
    "se devuelve en un SELECT": DECLARA + SET_TOP + "SELECT @Id AS nId",
    "nunca se lee": DECLARA + SET_TOP,
    "una de dos variables se usa": DECLARA + "SELECT TOP 1 @Id = nId, @n = nTipo FROM dbo.T WHERE c = @c\n"
                                   "IF @Id IS NULL RETURN\nSELECT @n",
    "SET @v += (SELECT TOP 1 …)": DECLARA + "SET @Id = 0\nSET @Id += (SELECT TOP 1 nId FROM dbo.T WHERE c = @c)\n"
                                  "IF @Id IS NULL RETURN",
    "SELECT TOP 1 sin asignar": DECLARA + "SELECT TOP 1 nId FROM dbo.T WHERE c = @c",
    "IF (SELECT TOP 1 …) = valor": DECLARA + "IF (SELECT TOP 1 nTipo FROM dbo.T WHERE c = @c) = 1 PRINT 'x'",
    "la subconsulta va dentro de un cálculo": DECLARA + "SET @Id = 1 + (SELECT TOP 1 nId FROM dbo.T WHERE c = @c)\n"
                                              "IF @Id IS NULL RETURN",
}


@unittest.skipUnless(HAY_SCRIPTDOM, "Requiere ScriptDom (SSMS)")
class TopSoloEsNuloTest(unittest.TestCase):
    def _hallazgos(self, sql):
        return [h for h in validar_estructura(sql) if h.regla == REGLA]

    def test_no_se_marca(self):
        for caso, sql in NO_SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertEqual(self._hallazgos(sql), [], sql)

    def test_se_marca(self):
        for caso, sql in SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertEqual(len(self._hallazgos(sql)), 1, sql)


if __name__ == "__main__":
    unittest.main()
