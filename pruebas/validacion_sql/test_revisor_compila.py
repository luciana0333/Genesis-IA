# -*- coding: utf-8 -*-
"""Si la DLL de ScriptDom está en la PC, el revisor (scriptdom_revisor.cs) tiene que compilar (11 dic.: un nombre repetido
lo dejó sin compilar y las pruebas del Validador se saltaban en silencio, con la suite en «OK»)."""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, buscar_dll


@unittest.skipUnless(buscar_dll(), "ScriptDom no está instalado en esta PC")
class RevisorCompila(unittest.TestCase):
    def test_revisor_disponible(self):
        estado = LECTOR_SCRIPTDOM.estado()
        self.assertTrue(estado.get("disponible"), estado)
        self.assertTrue(estado.get("revisor"), estado.get("motivoRevisor"))


if __name__ == "__main__":
    unittest.main()
