import unittest

from app.analizadores.analizador_diccionario_procedimientos import verificar_diccionario
from app.analizadores.analizador_diccionario_tablas import verificar_diccionario_tablas

TABLA_SIN_ESQUEMA = """CREATE TABLE Cliente (
    nClienteId INT IDENTITY(1,1) NOT NULL,
    CONSTRAINT PK_Cliente PRIMARY KEY CLUSTERED (nClienteId)
);"""

PROC_SIN_ESQUEMA = """CREATE PROCEDURE PA_Cliente_Consultar
    @nClienteId INT
AS
BEGIN
    SELECT nClienteId FROM dbo.Cliente WHERE nClienteId = @nClienteId;
END;"""


def reglas(hallazgos):
    return [h.regla for h in hallazgos]


class TestEsquemaDeclarado(unittest.TestCase):
    def test_tabla_sin_esquema(self):
        # Usuaria, 9 dic.: el esquema de la tabla lo revisa el módulo Tablas; Diccionarios solo lo del diccionario.
        hallazgos = verificar_diccionario_tablas(TABLA_SIN_ESQUEMA, "")
        self.assertNotIn("OBJETO_SIN_ESQUEMA", reglas(hallazgos))
        self.assertFalse(any("None." in h.mensaje for h in hallazgos))

    def test_tabla_con_esquema(self):
        sql = TABLA_SIN_ESQUEMA.replace("CREATE TABLE Cliente", "CREATE TABLE dbo.Cliente")
        self.assertNotIn("OBJETO_SIN_ESQUEMA", reglas(verificar_diccionario_tablas(sql, "")))

    def test_procedimiento_sin_esquema_igual_se_revisa(self):
        hallazgos = verificar_diccionario(PROC_SIN_ESQUEMA, "")
        # Usuaria, 9 dic.: el esquema del procedimiento lo revisa Procedimientos, no Diccionarios.
        self.assertNotIn("OBJETO_SIN_ESQUEMA", reglas(hallazgos))
        # Antes, sin esquema no se revisaba nada: ahora también reporta lo demás (aquí, que no trae diccionario).
        self.assertIn("CREATE_SIN_DICCIONARIO", reglas(hallazgos))
        self.assertFalse(any("None." in h.mensaje for h in hallazgos))

    def test_procedimiento_con_esquema(self):
        sql = PROC_SIN_ESQUEMA.replace("PROCEDURE PA_", "PROCEDURE dbo.PA_")
        self.assertNotIn("OBJETO_SIN_ESQUEMA", reglas(verificar_diccionario(sql, "")))


if __name__ == "__main__":
    unittest.main()
