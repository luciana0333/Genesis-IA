# -*- coding: utf-8 -*-
"""Cambio registrado suelto en el encabezado (usuaria, 12 dic., PRB11 dbo.pa_RiesgosReporteCreditoNoDesembolsado):
el cambio está, pero no en una sección de control de cambios. No se dice que falta: se pide ordenarlo debajo."""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal

CUERPO = "ALTER PROCEDURE dbo.PA_Prueba_Sel_Uno (@n INT)\nAS\nBEGIN\n    SELECT @n\nEND\n"
SUELTO = ("-- Author:  Y149\n-- Fecha Actualizacion: 15/08/2023\n"
          "-- Modificacion: Adecuación para de pérdida de cobertura REACTIVA.\n")
COMPLETO = ("-- Nombre : dbo.PA_Prueba_Sel_Uno\n-- Autor  : RODC\n-- Fecha  : 2012-02-07\n"
            "-- Descripcion : Prueba\n-- Ejemplo: EXEC dbo.PA_Prueba_Sel_Uno 1\n")
FINAL = ("Se recomienda completar los datos que faltan y registrar el cambio debajo, en una sección «Control de cambios» "
         "(Fecha | Autor | Descripción), ya que así se mantiene el orden y la consistencia con el modelo documentado.")


def _encabezado(texto):
    return [h.mensaje for h in verificar_procedimiento_normal(texto) if h.regla == "ENCABEZADO_PROCEDIMIENTO"]


class CambioSuelto(unittest.TestCase):
    def test_solo_el_cambio_suelto(self):
        self.assertEqual(_encabezado(COMPLETO + SUELTO + CUERPO), [
            "Se identificó que el encabezado registra el cambio (Fecha Actualizacion, Modificacion) fuera de una "
            "sección de control de cambios. Se recomienda registrarlo debajo, en una sección «Control de cambios» "
            "(Fecha | Autor | Descripción), ya que así se mantiene el orden y la consistencia con el modelo documentado."])

    def test_caso_real_con_datos_que_faltan(self):
        encabezado = ("-- Autor  : RODC Req. Proyecto 11356\n-- Fecha  : 2012-02-07\n-- Descripcion : Prueba\n" + SUELTO)
        self.assertEqual(_encabezado(encabezado + CUERPO), [
            "Se identificó que el encabezado del procedimiento no indica el nombre del procedimiento ni el ejemplo de "
            "ejecución (EXEC). También registra el cambio (Fecha Actualizacion, Modificacion) fuera de una sección de "
            "control de cambios. " + FINAL])

    def test_con_seccion_de_control_de_cambios_no_se_marca(self):
        texto = COMPLETO + "-- Control de cambios\n-- Fecha Modificacion: 15/08/2023 Y149 Ajuste\n" + CUERPO
        self.assertEqual(_encabezado(texto), [])

    def test_sin_ningun_cambio_sigue_diciendo_que_falta(self):
        [mensaje] = _encabezado(COMPLETO + CUERPO)
        self.assertIn("no indica el control de cambios", mensaje)


if __name__ == "__main__":
    unittest.main()
