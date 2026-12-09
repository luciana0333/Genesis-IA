import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { Boton } from '../../components/Boton';
import { EditorCodigo } from '../../components/EditorCodigo';
import { EncabezadoSeccion } from '../../components/EncabezadoSeccion';
import {
  IconoAgregar, IconoArchivo, IconoBaseDatos, IconoCapas, IconoCerrar, IconoCodigo, IconoFuncion, IconoEjecutar, IconoGlobo, IconoLimpiar, IconoMotor, IconoNegocio,
  IconoRestaurar, IconoSeveridadMedia,
} from '../../components/Iconos';
import { PanelHallazgos } from '../../components/PanelHallazgos';
import { TarjetaEditor } from '../../components/TarjetaEditor';
import { OPCIONES_SELECTOR } from '../../config/revisiones';
import { AvisoFaltaDiccionario } from './AvisoFaltaDiccionario';
import { AprobarSiglas } from './AprobarSiglas';
import { CampoNombre } from './CampoNombre';
import { BarraRecorrido, VerEnCodigo } from './VerEnCodigo';
import { tituloHallazgo } from '../../config/reglas';
import { GeneradorDiccionario } from './GeneradorDiccionario';
import { CopiarConsulta } from '../../components/CopiarConsulta';
import { MetricasSeveridad } from './MetricasSeveridad';
import {
  detectarTipoDiccionario, detectarTipoObjeto, extraerNombresObjetos, resumirNombresObjetos,
} from '../../utils/deteccionObjeto';
import { grupoDelRecorrido } from '../../utils/recorrido';
import { useAuditoria } from './useAuditoria';
import { useAlPedirEjemplo } from '../../hooks/useVerEjemplo';
import { tomarTraspaso } from '../bitbucket/traspaso';

// Observaciones de «falta documentar»: la primera presente ofrece el script del diccionario faltante.
// A qué tipo de nombre pertenece cada observación de «sigla por validar».
const TIPO_DE_SIGLA = {
  TABLA_NOMBRE_CON_SIGLA: 'tabla',
  COLUMNA_NOMBRE_CON_SIGLA: 'columna',
  PROCEDIMIENTO_NOMBRE_CON_SIGLA: 'procedimiento',
};

const REGLAS_DICCIONARIO_FALTANTE = [
  'TABLA_SIN_DESCRIPCION',
  'PROCEDIMIENTO_SIN_DESCRIPCION',
  'COLUMNA_FALTANTE',
  'PARAMETRO_FALTANTE',
];

function esAtajoEjecutar(evento) {
  return evento.key === 'Enter' && (evento.ctrlKey || evento.metaKey);
}

/**
 * Espacio de trabajo de las revisiones por reglas (Diccionarios, Tablas,
 * Reportes y Procedimientos). Se monta una instancia por vista, así cada pestaña
 * arranca con su propio ejemplo y sin resultados de otra.
 */
export function AuditoriaWorkspace({ vista }) {
  const ids = useId();
  // «Ver» del resumen por severidad baja hasta los resultados.
  const resultadosRef = useRef(null);
  // Código que llegó de la pestaña Bitbucket («Abrir en …»): se toma una vez, al montar el módulo.
  const [traspaso] = useState(() => tomarTraspaso(vista.id));
  const {
    tipoRevision,
    revision,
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
  } = useAuditoria(vista.tipoRevision, traspaso);

  // "Ver ejemplo" del encabezado: carga el ejemplo y lo revisa.
  useAlPedirEjemplo(revisarEjemplo);

  const esSelectorVisible = vista.id === 'diccionario';

  // En Diccionarios el tipo se ajusta solo según el SQL pegado (tabla o
  // procedimiento), para que nunca se apliquen las reglas equivocadas.
  const alCambiarSql = (valor) => {
    actualizarCampo('sqlObject', valor);
    // El nombre se completa con el del CREATE/ALTER pegado (con varios objetos,
    // el primero y cuántos más hay), salvo que el usuario lo haya escrito a mano
    // (distinto del que traía el SQL anterior).
    const nombreSql = resumirNombresObjetos(extraerNombresObjetos(valor));
    const nombreAnterior = resumirNombresObjetos(extraerNombresObjetos(campos.sqlObject));
    const nombreEsAutomatico = !campos.objetoNombre.trim() || campos.objetoNombre === nombreAnterior;
    // En Procedimientos, un script sin CREATE no trae nombre: el automático del código anterior se borra.
    const cambiaNombre = nombreSql || (tiposObjeto && nombreAnterior);
    if (cambiaNombre && nombreEsAutomatico && nombreSql !== campos.objetoNombre) actualizarCampo('objetoNombre', nombreSql);
    if (!esSelectorVisible) return;
    const detectado = detectarTipoDiccionario(valor);
    if (detectado && detectado !== tipoRevision) ajustarTipo(detectado);
  };
  // Tablas: al pegar el script completo (tablas + índices), los CREATE INDEX pasan solos a la cajita Índices
  // (usuaria, 7 dic.). Solo al pegar: mientras se escribe a mano no se mueve nada (se separa al revisar).
  const recienPegado = useRef(false);
  const alCambiarObjeto = (valor) => {
    const pegado = recienPegado.current;
    recienPegado.current = false;
    const separados = pegado ? separarIndicesDe({ ...campos, sqlObject: valor }) : null;
    if (!separados) {
      alCambiarSql(valor);
      return;
    }
    alCambiarSql(separados.sqlObject);
    actualizarCampo('indicesScript', separados.indicesScript);
  };
  const nombresDelSql = extraerNombresObjetos(campos.sqlObject);
  // Procedimientos: pestañas Procedimiento · Función · Script de datos (usuaria, 29 nov.). Genesis elige sola al pegar;
  // lo que elija la usuaria vale mientras el código siga siendo del mismo tipo detectado.
  const tiposObjeto = revision.tiposObjeto;
  const detectado = tiposObjeto ? detectarTipoObjeto(campos.sqlObject) : null;
  const [objetoElegido, setObjetoElegido] = useState(null);
  const tipoObjeto = objetoElegido && objetoElegido.para === detectado ? objetoElegido.tipo : detectado ?? 'procedimiento';
  const objeto = tiposObjeto ? tiposObjeto[tipoObjeto] : null;
  const elegidoSolo = Boolean(detectado) && !(objetoElegido && objetoElegido.para === detectado);
  // La revisión usa las reglas de la pestaña elegida (función: FN_, esquema, extensión y encabezado).
  useEffect(() => {
    if (tiposObjeto && campos.tipoObjeto !== tipoObjeto) actualizarCampo('tipoObjeto', tipoObjeto);
  }, [tiposObjeto, tipoObjeto, campos.tipoObjeto, actualizarCampo]);
  const ICONOS_OBJETO = { procedimiento: <IconoCodigo />, funcion: <IconoFuncion />, script: <IconoArchivo /> };
  const pestanasObjeto = tiposObjeto && (
    // Opción 1 elegida (usuaria, 29 nov.): rótulo «Tipo de objeto» y las tres opciones en una pastilla; «Detectado» es un
    // punto rojo (el texto queda para lectores de pantalla).
    <div className="pestanas-objeto">
      <span className="pestanas-objeto-rotulo" aria-hidden="true">Tipo de objeto</span>
      <div className="pestanas-objeto-grupo" role="tablist" aria-label="Tipo de objeto">
        {Object.entries(tiposObjeto).map(([id, tipo]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tipoObjeto === id}
            className={tipoObjeto === id ? 'pestana-objeto activa' : 'pestana-objeto'}
            onClick={() => setObjetoElegido({ tipo: id, para: detectado })}
          >
            {ICONOS_OBJETO[id]}
            {tipo.etiqueta}
            {tipoObjeto === id && elegidoSolo && (
              <span className="pestana-objeto-detectado" title="Detectado por Genesis">
                <span className="sr-only">Detectado</span>
              </span>
            )}
          </button>
        ))}
      </div>
    </div>
  );
  const tieneDiccionario = Boolean(revision.diccionario);
  const tieneIndices = Boolean(revision.indices);
  // La cajita de índices está plegada: se abre con «Agregar índices» o si ya trae código.
  const [indicesAbiertos, setIndicesAbiertos] = useState(false);
  const mostrarIndices = tieneIndices && (indicesAbiertos || Boolean((campos.indicesScript ?? '').trim()));
  const quitarIndices = () => {
    actualizarCampo('indicesScript', '');
    setIndicesAbiertos(false);
  };
  // Esquema (Tablas, usuaria 29 nov.): oculto hasta «Añadir esquema»; llega aparte, en su propia carpeta.
  const tieneEsquema = Boolean(revision.esquema);
  const [esquemaAbierto, setEsquemaAbierto] = useState(false);
  const mostrarEsquema = tieneEsquema && (esquemaAbierto || Boolean((campos.esquemaScript ?? '').trim()));
  const quitarEsquema = () => {
    actualizarCampo('esquemaScript', '');
    setEsquemaAbierto(false);
  };
  const contarLineas = (texto = '') => (texto.trim() ? texto.split('\n').length : 0);
  const lineasSql = contarLineas(campos.sqlObject);
  const lineasDiccionario = tieneDiccionario ? contarLineas(campos.dictScript) : 0;
  const lineasIndices = tieneIndices ? contarLineas(campos.indicesScript) : 0;
  const lineasEsquema = tieneEsquema ? contarLineas(campos.esquemaScript) : 0;
  const hayCodigo = lineasSql > 0 || lineasIndices > 0 || lineasEsquema > 0;
  const lineasSegunda = tieneDiccionario ? lineasDiccionario : lineasIndices + lineasEsquema;
  const resumenLineas = lineasSql && lineasSegunda ? `${lineasSql} + ${lineasSegunda} líneas` : `${lineasSql || lineasSegunda} líneas`;
  const cargando = resultado.estado === 'cargando';
  // Ventana «Falta el diccionario»: se pegó el objeto pero no su documentación.
  const [avisoDiccionario, setAvisoDiccionario] = useState(false);

  const alEnviar = (evento) => {
    evento.preventDefault();
    if (cargando) return;
    if (tieneDiccionario && campos.sqlObject.trim() && !campos.dictScript.trim()) {
      setAvisoDiccionario(true);
      return;
    }
    revisar();
  };

  const cerrarAviso = useCallback(() => setAvisoDiccionario(false), []);

  // El script del diccionario faltante se ofrece una sola vez, en la primera observación de «falta documentar».
  const faltante = resultado.diccionarioFaltante;
  const reglaConScript = faltante
    && REGLAS_DICCIONARIO_FALTANTE.find((regla) => resultado.hallazgos.some((hallazgo) => hallazgo.regla === regla));
  // «Ver en el código» (Diccionarios, Tablas y procedimientos): cajita y líneas marcadas en rojo.
  // La marca vale solo para el resultado en el que se pidió (una revisión nueva la quita).
  const [marcaPedida, setMarca] = useState(null);
  const marca = marcaPedida?.resultado === resultado ? marcaPedida : null;
  // Cajita de la línea de cada observación: sin sección es el código principal; «general» no apunta a una línea.
  const CAJITAS = { objeto: 'objeto', diccionario: 'diccionario', indices: 'indices', esquema: 'esquema' };
  const verEnCodigo = (seccion, lineas, recorrido = null, hallazgo = null) => {
    // La clave cambia en cada clic, para volver a llevar a la línea aunque sea la misma.
    setMarca((anterior) => ({
      seccion, lineas, resultado, recorrido, hallazgo, indice: 0, clave: (anterior?.clave ?? 0) + 1,
    }));
  };
  // Si la observación trae las líneas de cada viñeta (una tabla y sus usos), en cuál se está.
  const grupoActual = marca?.hallazgo ? grupoDelRecorrido(marca.hallazgo.grupos, marca.indice) : null;
  // Recorrer una a una las líneas de la observación (barra flotante «4 de 20 ‹ ›»).
  const irALinea = (paso) => {
    setMarca((anterior) => anterior && ({
      ...anterior,
      indice: (anterior.indice + paso + anterior.lineas.length) % anterior.lineas.length,
      clave: anterior.clave + 1,
    }));
  };
  const botonVerEnCodigo = (hallazgo) => {
    const seccion = hallazgo.seccion ? CAJITAS[hallazgo.seccion] : 'objeto';
    if (!seccion || !hallazgo.linea) return null;
    const lineas = hallazgo.lineas?.length ? hallazgo.lineas : [hallazgo.linea];
    // Con varias líneas, la barra «1 de N ‹ ›» permite ir de un error al otro.
    const recorrido = lineas.length > 1 ? tituloHallazgo(hallazgo) : null;
    return <VerEnCodigo onVer={() => verEnCodigo(seccion, lineas, recorrido, hallazgo)} />;
  };
  // Una fila puede estar en otra cajita que la observación (ALTER: lo que falta en el objeto, lo que se agrega en
  // el diccionario): manda la cajita de la fila que se está recorriendo.
  const seccionDeFila = grupoActual ? CAJITAS[marca.hallazgo.grupos[grupoActual.vineta].seccion] : null;
  const seccionActual = seccionDeFila ?? marca?.seccion;
  // Con viñetas por tabla, solo se marcan en rojo las líneas de la tabla que se está recorriendo.
  const marcadasEn = (seccion) => {
    if (seccionActual !== seccion) return [];
    return grupoActual ? marca.hallazgo.grupos[grupoActual.vineta].lineas : marca.lineas;
  };
  const enfocarEn = (seccion) => (
    seccionActual === seccion ? { linea: marca.lineas[marca.indice], clave: marca.clave } : null
  );
  // Dónde aparece cada sigla en toda la revisión: { TPPP: { tabla: 2, columna: 12 } }.
  const usosDeSiglas = {};
  for (const hallazgo of resultado.hallazgos ?? []) {
    const tipo = TIPO_DE_SIGLA[hallazgo.regla];
    if (!tipo) continue;
    for (const [sigla, cantidad] of Object.entries(hallazgo.usoSiglas ?? {})) {
      usosDeSiglas[sigla] = { ...usosDeSiglas[sigla], [tipo]: (usosDeSiglas[sigla]?.[tipo] ?? 0) + cantidad };
    }
  }
  const accionesHallazgo = (hallazgo) => (
    <>
      {botonVerEnCodigo(hallazgo)}
      {hallazgo.consulta && <CopiarConsulta consulta={hallazgo.consulta} />}
      {hallazgo.siglas?.length > 0 && (
        <AprobarSiglas siglas={hallazgo.siglas} usos={usosDeSiglas} onActualizar={() => revisar()} />
      )}
      {reglaConScript && hallazgo.regla === reglaConScript && <GeneradorDiccionario faltante={faltante} />}
    </>
  );
  const anadirDiccionario = () => {
    setAvisoDiccionario(false);
    const editor = document.getElementById(`${ids}-diccionario`);
    editor?.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
    editor?.focus();
  };
  const revisarSinDiccionario = () => {
    setAvisoDiccionario(false);
    revisar(campos, { sinDiccionario: true });
  };

  const alPresionarTecla = (evento) => {
    if (esAtajoEjecutar(evento)) evento.currentTarget.requestSubmit();
  };

  return (
    <section className="workspace">
      <MetricasSeveridad
        conteo={conteo}
        subtitulos={vista.resultados.subtitulos}
        onVerHallazgos={() => resultadosRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
      />

      <section className="panel">
        <div className="panel-header">
          <EncabezadoSeccion
            etiqueta="Paso 1 · Configuración"
            titulo="Configuración de la auditoría"
            descripcion={`Pega el código del objeto y ejecuta las reglas de ${vista.resultados.nombre.toLowerCase()}.`}
          />
        </div>

        <form className="panel-body" onSubmit={alEnviar} onKeyDown={alPresionarTecla} noValidate>
          {/* Con el nombre solo (Reportes), la cajita usa más ancho para que el nombre largo entre en una línea. */}
          <div
            className={revision.permiteDbcmaica || revision.permiteMotor ? 'control-row control-row--base'
              : esSelectorVisible ? 'control-row' : 'control-row control-row--solo-nombre'}
          >
            {esSelectorVisible && (
              <div className="field-group">
                <label className="field-label" htmlFor={`${ids}-tipo`}>Tipo de revisión</label>
                <select className="campo-icono campo-icono-tipo" id={`${ids}-tipo`} value={tipoRevision} onChange={(evento) => cambiarTipo(evento.target.value)}>
                  {OPCIONES_SELECTOR.map((opcion) => (
                    <option key={opcion.id} value={opcion.id}>{opcion.etiquetaSelector}</option>
                  ))}
                </select>
                <p className="field-note">Se ajusta solo según el SQL que pegues.</p>
              </div>
            )}

            <div className="field-group">
              <label className="field-label" htmlFor={`${ids}-objeto`}>{objeto?.nombre ?? revision.etiquetaObjeto}</label>
              <CampoNombre
                id={`${ids}-objeto`}
                valor={campos.objetoNombre}
                // Con varios objetos, al pasar el mouse se ven todos los nombres.
                title={nombresDelSql.length > 1 ? nombresDelSql.join('\n') : undefined}
                onCambiar={(valor) => actualizarCampo('objetoNombre', valor)}
              />
            </div>

            {revision.permiteDbcmaica && (
              <div className="field-group">
                <span className="field-label" id={`${ids}-base`}>Base de datos</span>
                <div className="selector-base" role="radiogroup" aria-labelledby={`${ids}-base`}>
                  {[
                    { valor: false, etiqueta: 'Otra base de datos', icono: <IconoGlobo /> },
                    { valor: true, etiqueta: 'DBCMAICA', icono: <IconoBaseDatos /> },
                  ].map((opcion) => (
                    <label key={opcion.etiqueta} className={campos.esDbcmaica === opcion.valor ? 'activa' : undefined}>
                      <input
                        type="radio"
                        name={`${ids}-base`}
                        checked={campos.esDbcmaica === opcion.valor}
                        onChange={() => actualizarCampo('esDbcmaica', opcion.valor)}
                      />
                      {opcion.icono}
                      {opcion.etiqueta}
                    </label>
                  ))}
                </div>
              </div>
            )}

            {revision.permiteDbcmaica && (
              <p className="nota-base">
                <IconoSeveridadMedia />
                En DBCMAICA las columnas de texto pueden omitir COLLATE.
              </p>
            )}

            {revision.permiteMotor && (
              <div className="field-group">
                <span className="field-label" id={`${ids}-motor`}>Tipo de procedimiento</span>
                <div className="selector-base" role="radiogroup" aria-labelledby={`${ids}-motor`}>
                  {[
                    { valor: false, etiqueta: 'De negocio', icono: <IconoNegocio /> },
                    { valor: true, etiqueta: 'Del motor', icono: <IconoMotor /> },
                  ].map((opcion) => (
                    <label key={opcion.etiqueta} className={Boolean(campos.esDelMotor) === opcion.valor ? 'activa' : undefined}>
                      <input
                        type="radio"
                        name={`${ids}-motor`}
                        checked={Boolean(campos.esDelMotor) === opcion.valor}
                        onChange={() => actualizarCampo('esDelMotor', opcion.valor)}
                      />
                      {opcion.icono}
                      {opcion.etiqueta}
                    </label>
                  ))}
                </div>
                <p className="nota-base nota-base--campo">
                  <IconoSeveridadMedia />
                  Los procedimientos del motor de base de datos pueden usar SELECT *.
                </p>
              </div>
            )}
          </div>

          <div className="editor-grid">
            <TarjetaEditor
              className={tieneDiccionario ? 'field-card-primary' : 'field-card-primary field-card-full'}
              numero={1}
              etiqueta={(objeto?.sql ?? revision.sql).etiqueta}
              htmlFor={`${ids}-sql`}
              estado="Requerido"
              ayuda={(objeto?.sql ?? revision.sql).ayuda}
              pestanas={pestanasObjeto}
              acciones={
                <button type="button" className="link-btn" onClick={restaurarEjemplo} title="Volver a cargar el script de ejemplo">
                  <IconoRestaurar />
                  Restaurar ejemplo
                </button>
              }
            >
              <EditorCodigo
                id={`${ids}-sql`}
                valor={campos.sqlObject}
                onCambiar={(valor) => {
                  setMarca(null);
                  alCambiarObjeto(valor);
                }}
                onPegar={() => { recienPegado.current = true; }}
                marcadas={marcadasEn('objeto')}
                enfocar={enfocarEn('objeto')}
                placeholder={objeto?.placeholder ?? 'CREATE PROCEDURE ...'}
              />
            </TarjetaEditor>

            {tieneDiccionario && (
              <TarjetaEditor
                className="field-card-secondary"
                numero={2}
                etiqueta={revision.diccionario.etiqueta}
                htmlFor={`${ids}-diccionario`}
                estado="Requerido"
                ayuda={
                  <>Pega aquí el script de <code>sp_addextendedproperty</code> para {revision.diccionario.objetivo}.</>
                }
              >
                <EditorCodigo
                  id={`${ids}-diccionario`}
                  valor={campos.dictScript}
                  onCambiar={(valor) => {
                    setMarca(null);
                    actualizarCampo('dictScript', valor);
                  }}
                  marcadas={marcadasEn('diccionario')}
                  enfocar={enfocarEn('diccionario')}
                  placeholder="EXEC sys.sp_addextendedproperty ..."
                />
              </TarjetaEditor>
            )}

            {tieneEsquema && !mostrarEsquema && (
              <button type="button" className="agregar-esquema" onClick={() => setEsquemaAbierto(true)}>
                <span className="agregar-esquema-banda" aria-hidden="true"><IconoCapas /></span>
                <span className="agregar-esquema-texto">
                  <strong>Añadir esquema</strong>
                  <span>Opcional. Úsalo solo si el cambio trae un <code>CREATE SCHEMA</code>.</span>
                </span>
                <span className="agregar-esquema-accion" aria-hidden="true"><IconoAgregar />Añadir</span>
              </button>
            )}

            {mostrarEsquema && (
              <TarjetaEditor
                className="field-card-full field-card-esquema"
                numero={2}
                etiqueta={revision.esquema.etiqueta}
                htmlFor={`${ids}-esquema`}
                estado="Opcional"
                requerido={false}
                ayuda={revision.esquema.ayuda}
                acciones={
                  <button type="button" className="link-btn" onClick={quitarEsquema} title="Quitar el esquema de la revisión">
                    <IconoCerrar />
                    Quitar
                  </button>
                }
              >
                <EditorCodigo
                  id={`${ids}-esquema`}
                  valor={campos.esquemaScript ?? ''}
                  onCambiar={(valor) => {
                    setMarca(null);
                    actualizarCampo('esquemaScript', valor);
                  }}
                  marcadas={marcadasEn('esquema')}
                  enfocar={enfocarEn('esquema')}
                  filas={3}
                  placeholder="CREATE SCHEMA ..."
                />
              </TarjetaEditor>
            )}

            {tieneIndices && avisoIndices && (
              <p className="nota-base nota-base--campo aviso-indices" role="status">
                <IconoSeveridadMedia />
                {avisoIndices}
                <button type="button" className="link-btn" onClick={() => setAvisoIndices('')} title="Cerrar el aviso">
                  <IconoCerrar />
                </button>
              </p>
            )}

            {tieneIndices && !mostrarIndices && (
              <button type="button" className="agregar-indices" onClick={() => setIndicesAbiertos(true)}>
                <span className="agregar-indices-icono" aria-hidden="true"><IconoAgregar /></span>
                Agregar índices de la tabla
              </button>
            )}

            {mostrarIndices && (
              <TarjetaEditor
                className="field-card-full field-card-indices"
                numero={mostrarEsquema ? 3 : 2}
                etiqueta={revision.indices.etiqueta}
                htmlFor={`${ids}-indices`}
                estado="Opcional"
                requerido={false}
                ayuda={revision.indices.ayuda}
                acciones={
                  <button type="button" className="link-btn" onClick={quitarIndices} title="Quitar los índices de la revisión">
                    <IconoCerrar />
                    Quitar
                  </button>
                }
              >
                <EditorCodigo
                  id={`${ids}-indices`}
                  valor={campos.indicesScript ?? ''}
                  onCambiar={(valor) => {
                    setMarca(null);
                    actualizarCampo('indicesScript', valor);
                  }}
                  marcadas={marcadasEn('indices')}
                  enfocar={enfocarEn('indices')}
                  filas={5}
                  placeholder="CREATE NONCLUSTERED INDEX ..."
                />
              </TarjetaEditor>
            )}
          </div>

          <div className="action-bar">
            <div className="btn-group">
              <Boton type="submit" icono={<IconoEjecutar />} cargando={cargando} atajo={['Ctrl', 'Enter']}>
                Ejecutar revisión
              </Boton>
              <Boton variante="secundario" icono={<IconoLimpiar />} onClick={limpiar}>Limpiar</Boton>
            </div>
            <p className={`estado-revision${hayCodigo ? ' listo' : ''}`} role="status">
              <i aria-hidden="true" />
              {hayCodigo ? `Listo para revisar · ${resumenLineas}` : 'Pega el código para iniciar la revisión'}
            </p>
          </div>
        </form>

        {marca?.recorrido && (
          <BarraRecorrido
            titulo={marca.recorrido}
            linea={marca.lineas[marca.indice]}
            posicion={marca.indice + 1}
            total={marca.lineas.length}
            grupo={grupoActual}
            onAnterior={() => irALinea(-1)}
            onSiguiente={() => irALinea(1)}
            onCerrar={() => setMarca(null)}
          />
        )}

        {avisoDiccionario && (
          <AvisoFaltaDiccionario
            objeto={tipoRevision}
            nombre={campos.objetoNombre.trim()}
            onAnadir={anadirDiccionario}
            onRevisarSinDiccionario={revisarSinDiccionario}
            onCerrar={cerrarAviso}
          />
        )}

        <div className="panel-footer" ref={resultadosRef}>
          <PanelHallazgos
            titulo={vista.resultados.titulo}
            estado={resultado.estado}
            hallazgos={resultado.hallazgos}
            validacion={resultado.validacion}
            mensajeError={resultado.mensaje}
            accionesHallazgo={accionesHallazgo}
            vinetaActiva={(hallazgo) => (hallazgo === marca?.hallazgo ? grupoActual?.vineta ?? null : null)}
            textos={{
              inicialTitulo: 'Listo para iniciar la revisión',
              pasos: [
                'Pega el código del objeto en el editor',
                <>Presiona «Ejecutar revisión» o <kbd>Ctrl</kbd> + <kbd>Enter</kbd></>,
                'Revisa cada hallazgo y cómo corregirlo',
              ],
              cargando: `Analizando las reglas de ${vista.resultados.nombre}...`,
              sinHallazgos: 'La revisión terminó sin hallazgos.',
              tituloError: 'No se pudo completar la revisión',
            }}
          />
        </div>
      </section>
    </section>
  );
}
