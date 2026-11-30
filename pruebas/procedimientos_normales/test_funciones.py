import unittest
from pathlib import Path

from app.analizadores.analizador_funciones import es_funcion, verificar_funcion
from app.bitbucket.codificacion import decodificar

ENCABEZADO = ("/***************************************\n"
              "' Copyright   :  CMAC ICA - 2026 / Todos los derechos reservados\n"
              "' Nombre      :  {nombre}\n"
              "' Descripcion :  Calcula la edad del cliente.\n"
              "' Autor / Fecha  :  LHBA / 2026-10-31\n"
              "' Control de Cambios  :\n"
              "' Fecha         Autor    Descripcion\n"
              "' Ejemplo de Ejecucion:\n"
              "'   SELECT {nombre}('2026-11-30')\n"
              "***************************************/\n")
CUERPO = "{accion} FUNCTION {nombre} (@dFecha DATE)\nRETURNS INT\nAS\nBEGIN\n    RETURN DATEDIFF(YEAR, @dFecha, GETDATE())\nEND"


def _funcion(nombre="dbo.FN_Cliente_Edad", accion="CREATE", encabezado=True):
    return (ENCABEZADO.format(nombre=nombre) if encabezado else "") + CUERPO.format(accion=accion, nombre=nombre)


def _reglas(sql):
    return sorted(h.regla for h in verificar_funcion(sql))


class TestFunciones(unittest.TestCase):
    """Reglas de función de la usuaria (29 nov.): buenas prácticas compartidas, FN_ en CREATE, esquema, 300 líneas y
    encabezado."""

    def test_funcion_correcta_sin_observaciones(self):
        self.assertTrue(es_funcion(_funcion()))
        self.assertEqual(_reglas(_funcion()), [])

    def test_funcion_real_de_la_usuaria(self):
        ruta = Path(r"C:\Users\USUARIO\Downloads\pruebas\pruebas\CONTABILIDAD.FN_Reprog956_Percibido.sql")
        if not ruta.exists():
            self.skipTest("La función de ejemplo no está en esta PC")
        texto, _ = decodificar(ruta.read_bytes())
        self.assertEqual(_reglas(texto), [])

    def test_create_sin_fn_y_sin_esquema(self):
        hallazgos = {h.regla: h for h in verificar_funcion(_funcion(nombre="Cliente_Edad"))}
        self.assertEqual(hallazgos["FUNCION_SIN_PREFIJO_FN"].severidad.value, "alto")
        self.assertIn("(ej.: FN_Cliente_Edad)", hallazgos["FUNCION_SIN_PREFIJO_FN"].mensaje)
        self.assertEqual(hallazgos["FUNCION_SIN_ESQUEMA"].severidad.value, "alto")

    def test_alter_solo_pide_el_esquema(self):
        self.assertEqual(_reglas(_funcion(nombre="dbo.Cliente_Edad", accion="ALTER")), [])
        self.assertEqual(_reglas(_funcion(nombre="Cliente_Edad", accion="ALTER")), ["FUNCION_SIN_ESQUEMA"])

    def test_desde_300_lineas_es_muy_extensa(self):
        relleno = "\n".join("    -- " if i % 2 else "    SET @n = @n + 1" for i in range(600))
        larga = _funcion().replace("BEGIN\n", "BEGIN\n    DECLARE @n INT = 0\n" + relleno + "\n", 1)
        extensa = [h for h in verificar_funcion(larga) if h.regla == "FUNCION_MUY_EXTENSA"]
        self.assertEqual(len(extensa), 1)
        self.assertEqual(extensa[0].severidad.value, "medio")
        # Los comentarios no cuentan como líneas de código.
        corta = _funcion().replace("BEGIN\n", "BEGIN\n" + "\n".join("    -- nota" for _ in range(400)) + "\n", 1)
        self.assertNotIn("FUNCION_MUY_EXTENSA", _reglas(corta))

    def test_encabezado(self):
        self.assertEqual(_reglas(_funcion(encabezado=False)), ["ENCABEZADO_FUNCION"])
        otro = _funcion().replace("' Nombre      :  dbo.FN_Cliente_Edad", "' Nombre      :  dbo.FN_Otra")
        distinto = [h for h in verificar_funcion(otro) if h.regla == "FUNCION_NOMBRE_ENCABEZADO_DISTINTO"]
        self.assertEqual(len(distinto), 1)
        self.assertIn("la función se crea como dbo.FN_Cliente_Edad", distinto[0].mensaje)
        self.assertIn("la función creada", distinto[0].mensaje)
        # El ejemplo de una función es un SELECT, no un EXEC.
        sin_ejemplo = _funcion().replace("'   SELECT dbo.FN_Cliente_Edad('2026-11-30')", "'   (pendiente)")
        self.assertIn("ejemplo de ejecución (SELECT)",
                      next(h.mensaje for h in verificar_funcion(sin_ejemplo) if h.regla == "ENCABEZADO_FUNCION"))

    def test_buenas_practicas_compartidas(self):
        con_estrella = _funcion().replace("RETURN DATEDIFF(YEAR, @dFecha, GETDATE())",
                                          "RETURN (SELECT TOP 1 * FROM dbo.Cliente)")
        self.assertIn("SELECT_ESTRELLA_PROHIBIDO", _reglas(con_estrella))

    def test_un_procedimiento_no_es_funcion(self):
        self.assertFalse(es_funcion("CREATE PROCEDURE dbo.PA_X AS SELECT dbo.FN_Y(1)"))


if __name__ == "__main__":
    unittest.main()
