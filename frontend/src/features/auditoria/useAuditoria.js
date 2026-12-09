import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { analizarObjeto, esCancelacion } from '../../api/cliente';
import { NOMBRE_OBJETO_INICIAL } from '../../config/ejemplos';
import { REVISIONES, construirSolicitud } from '../../config/revisiones';
import { useSolicitudCancelable } from '../../hooks/useSolicitudCancelable';
import { contarPorSeveridad } from '../../utils/hallazgos';
import { agregarIndices, avisoIndicesMovidos, separarIndices } from '../../utils/separarIndices';

const RESULTADO_INICIAL = { estado: 'inicial', hallazgos: [], mensaje: '' };

function camposDeEjemplo(tipoRevision, base) {
  const { ejemplo } = REVISIONES[tipoRevision];
  return {
    ...base, objetoNombre: ejemplo.nombre ?? base.objetoNombre, sqlObject: ejemplo.sql,
    dictScript: ejemplo.diccionario, indicesScript: ejemplo.indices ?? '', esquemaScript: '',
  };
}

/** Campos con la demo de "Ver ejemplo" (o el ejemplo, si la revisión no tiene demo). */
function camposDeDemo(tipoRevision, base) {
  const { demo, ejemplo } = REVISIONES[tipoRevision];
  const script = demo ?? ejemplo;
  return {
    ...base, objetoNombre: script.nombre ?? base.objetoNombre, sqlObject: script.sql,
    dictScript: script.diccionario, indicesScript: script.indices ?? '', esquemaScript: '',
  };
}

/**
 * Estado y acciones del formulario de auditoría de una vista.
 *
 * resultado.estado: 'inicial' | 'cargando' | 'listo' | 'error'
 */
export function useAuditoria(tipoInicial, traspaso = null) {
  // Con un traspaso de Bitbucket («Abrir en …») se arranca con su código en vez del ejemplo.
  const [tipoRevision, setTipoRevision] = useState(traspaso?.tipoRevision ?? tipoInicial);
  const [campos, setCampos] = useState(() => (traspaso
    ? {
      objetoNombre: '', dictScript: '', indicesScript: '', esquemaScript: '', esDbcmaica: false, esDelMotor: false,
      ...traspaso.campos,
    }
    : camposDeEjemplo(tipoInicial, { objetoNombre: NOMBRE_OBJETO_INICIAL, esDbcmaica: false, esDelMotor: false })));
  const [resultado, setResultado] = useState(RESULTADO_INICIAL);
  // «Se movieron N índices a la cajita Índices» (Tablas: el script completo pegado en la cajita de la tabla).
  const [avisoIndices, setAvisoIndices] = useState('');
  const { ejecutar, cancelar } = useSolicitudCancelable();

  /**
   * En Tablas, los CREATE INDEX que vinieron dentro del script de la tabla pasan a la cajita Índices (usuaria, 7 dic.).
   * Devuelve los campos como quedan, o null si no había nada que mover.
   */
  const separarIndicesDe = useCallback((camposActuales, tipo = tipoRevision) => {
    if (!REVISIONES[tipo].indices) return null;
    const separado = separarIndices(camposActuales.sqlObject);
    if (!separado) return null;
    setAvisoIndices(avisoIndicesMovidos(separado.cantidad));
    return {
      ...camposActuales,
      sqlObject: separado.tabla,
      indicesScript: agregarIndices(camposActuales.indicesScript, separado.indices),
    };
  }, [tipoRevision]);

  const actualizarCampo = useCallback((nombre, valor) => {
    setCampos((actuales) => ({ ...actuales, [nombre]: valor }));
  }, []);

  const cambiarTipo = useCallback((nuevoTipo) => {
    setTipoRevision(nuevoTipo);
    setCampos((actuales) => camposDeEjemplo(nuevoTipo, actuales));
    setAvisoIndices('');
  }, []);

  /** Ajusta el tipo sin tocar lo escrito (detección automática del SQL). */
  const ajustarTipo = useCallback((nuevoTipo) => {
    setTipoRevision(nuevoTipo);
  }, []);

  const restaurarEjemplo = useCallback(() => {
    setCampos((actuales) => camposDeEjemplo(tipoRevision, actuales));
  }, [tipoRevision]);

  const limpiar = useCallback(() => {
    cancelar();
    setCampos({
      objetoNombre: '', sqlObject: '', dictScript: '', indicesScript: '', esquemaScript: '', esDbcmaica: false, esDelMotor: false,
    });
    setResultado(RESULTADO_INICIAL);
    setAvisoIndices('');
  }, [cancelar]);

  /**
   * Revisa los campos actuales, o los indicados (p. ej. el ejemplo recién cargado).
   * `sinDiccionario`: el usuario confirmó revisar aunque no pegó el diccionario.
   */
  const revisar = useCallback(async (camposPedidos = campos, { sinDiccionario = false } = {}) => {
    // Si se escribió a mano (sin pegar) un CREATE INDEX en la cajita de la tabla, se separa ahora.
    const separados = separarIndicesDe(camposPedidos);
    if (separados) setCampos(separados);
    const camposARevisar = separados ?? camposPedidos;
    // En Tablas basta con los índices (de una tabla que ya existe) o con el esquema, que llega aparte.
    const soloIndices = REVISIONES[tipoRevision].indices
      && ((camposARevisar.indicesScript ?? '').trim() || (camposARevisar.esquemaScript ?? '').trim());
    if (!camposARevisar.sqlObject.trim() && !soloIndices) {
      setResultado({ estado: 'error', hallazgos: [], mensaje: 'Completa el SQL del objeto para iniciar la revisión.' });
      return;
    }
    // En una revisión de diccionario, el diccionario es obligatorio.
    if (REVISIONES[tipoRevision].diccionario && !camposARevisar.dictScript.trim() && !sinDiccionario) {
      setResultado({ estado: 'error', hallazgos: [], mensaje: 'Pega el código del diccionario para iniciar la revisión.' });
      return;
    }

    setResultado({ estado: 'cargando', hallazgos: [], mensaje: '' });
    try {
      const datos = await ejecutar((signal) =>
        analizarObjeto(construirSolicitud(tipoRevision, camposARevisar), { signal }),
      );
      setResultado({
        estado: 'listo',
        hallazgos: datos.hallazgos ?? [],
        mensaje: '',
        // Diccionarios: script de lo que falta documentar («Generar diccionario faltante»).
        diccionarioFaltante: datos.diccionarioFaltante ?? null,
        // Validador SQL Server, aparte de las buenas prácticas: {disponible, alcance, hallazgos} o {disponible: false, motivo}.
        validacion: datos.validacion ?? null,
      });
    } catch (error) {
      if (esCancelacion(error)) return;
      setResultado({ estado: 'error', hallazgos: [], mensaje: error.message });
    }
  }, [campos, tipoRevision, ejecutar, separarIndicesDe]);

  /** Carga la demo de la revisión y la revisa enseguida ("Ver ejemplo"). */
  const revisarEjemplo = useCallback(() => {
    const ejemplo = camposDeDemo(tipoRevision, campos);
    setCampos(ejemplo);
    revisar(ejemplo);
  }, [tipoRevision, campos, revisar]);

  // El código que llegó de Bitbucket se revisa apenas se abre el módulo (una sola vez).
  // Se agenda en vez de llamarse directo: en desarrollo React monta dos veces y la primera solicitud se cancelaría.
  const traspasoRevisado = useRef(false);
  useEffect(() => {
    if (!traspaso || traspasoRevisado.current) return undefined;
    const agenda = setTimeout(() => {
      traspasoRevisado.current = true;
      revisar();
    });
    return () => clearTimeout(agenda);
  }, [traspaso, revisar]);

  const conteo = useMemo(() => contarPorSeveridad(resultado.hallazgos), [resultado.hallazgos]);

  return {
    tipoRevision,
    revision: REVISIONES[tipoRevision],
    campos,
    resultado,
    conteo,
    avisoIndices,
    setAvisoIndices,
    separarIndicesDe,
    actualizarCampo,
    cambiarTipo,
    ajustarTipo,
    restaurarEjemplo,
    limpiar,
    revisar,
    revisarEjemplo,
  };
}
